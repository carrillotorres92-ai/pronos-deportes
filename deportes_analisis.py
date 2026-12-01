#!/usr/bin/env python3
"""Análisis partido a partido (sección «Análisis» del dashboard), como el del dashboard de fútbol:
titular, contexto de cada equipo, bajas y dudas publicadas, lectura del modelo y riesgo, más las
«claves» de la semana por liga. Se escribe solo con datos, así que se puede repetir cada día:

  - pronóstico, escenarios y recomendación: dashboard_datos/juegos.json (export + menús)
  - tabla, racha y ranking de poder: posiciones.json y ranking.json
  - local/visita, descanso y enfrentamientos previos: deportes_data/<LIGA>.csv
  - bajas: reporte de lesiones de ESPN (NBA, NFL y NHL; la NCAA y la LMP no tienen reporte público)

Correr después de deportes_menus.py y antes de partes.py:
    python deportes/deportes_analisis.py --hoy 2026-11-20
Salida: dashboard_datos/analisis.json
"""
import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

import pandas as pd

AQUI = Path(__file__).resolve().parent
os.environ.setdefault("DEPORTES_DATA_DIR", str(AQUI.parent / "deportes_data"))
sys.path.insert(0, str(Path.home() / ".claude/skills/deportes-predictor/scripts"))
sys.path.insert(0, str(AQUI))

from common import load, played  # noqa: E402
from deportes_export import LIGA, NCAA, conf_div  # noqa: E402
from deportes_menus import ESPN, espn_teams  # noqa: E402

OUT = AQUI / "dashboard_datos"
INV = {v: k for k, v in LIGA.items()}
ORDEN = ["NBA", "NFL", "NHL", "MLB", "LMP", "LMB", "NCAAM", "NCAAW"]
NOMBRE = {"NBA": "NBA", "NFL": "NFL", "NHL": "NHL", "MLB": "MLB", "LMP": "Liga Mexicana del Pacífico", "LMB": "Liga Mexicana de Beisbol", "NCAAM": "NCAA masculino", "NCAAW": "NCAA femenino"}
UNIDAD = {"nba": "puntos", "nfl": "puntos", "nhl": "goles", "mlb": "carreras", "lmp": "carreras", "lmb": "carreras", "ncaam": "puntos", "ncaaw": "puntos"}
HOLGADO = {"nba": 10, "nfl": 7, "nhl": 1, "mlb": 1, "lmp": 1, "lmb": 1, "ncaam": 10, "ncaaw": 10}
PAREJO = {"nhl": 0.56, "mlb": 0.56, "lmp": 0.56, "lmb": 0.56}   # en las ligas de pocos tantos todo es más parejo
BEIS = ("mlb", "lmp", "lmb")                                     # sin cansancio por jugar días seguidos
UA = {"User-Agent": "Mozilla/5.0 (pronosticos-dashboard)"}

ESTADO = {"Out": (0, "fuera"), "Suspension": (0, "suspendido"), "Doubtful": (1, "duda seria"),
          "Questionable": (2, "duda"), "Day-To-Day": (2, "día a día"), "Injured Reserve": (3, "en la lista de lesionados")}
PARTE = {"knee": "rodilla", "ankle": "tobillo", "hamstring": "isquiotibial", "foot": "pie", "back": "espalda",
         "hip": "cadera", "groin": "ingle", "shoulder": "hombro", "calf": "pantorrilla", "concussion": "conmoción",
         "illness": "enfermedad", "wrist": "muñeca", "hand": "mano", "finger": "dedo", "toe": "dedo del pie",
         "achilles": "tendón de Aquiles", "elbow": "codo", "quadriceps": "cuádriceps", "thigh": "muslo",
         "abdomen": "abdomen", "oblique": "oblicuo", "neck": "cuello", "chest": "pecho", "ribs": "costillas",
         "head": "cabeza", "face": "cara", "upper body": "tren superior", "lower body": "tren inferior",
         "personal": "motivos personales", "rest": "descanso", "leg": "pierna", "shin": "espinilla",
         "pectoral": "pectoral", "heel": "talón", "thumb": "pulgar", "lower leg": "pierna", "undisclosed": "sin detalle",
         "coach's decision": "decisión técnica", "not injury related": "sin lesión", "eye": "ojo", "knee - acl": "ligamento de la rodilla",
         "jaw": "mandíbula", "nose": "nariz", "forearm": "antebrazo", "arm": "brazo", "torso": "torso", "spine": "columna",
         "kidney": "riñón", "lung": "pulmón", "toe - turf toe": "dedo del pie", "foot - plantar fasciitis": "fascitis plantar",
         "biceps": "bíceps", "triceps": "tríceps", "knee - mcl": "ligamento de la rodilla", "suspension": "suspensión",
         "contract dispute": "disputa de contrato", "knee - meniscus": "menisco", "shoulder - labrum": "hombro"}
ESTADO_TXT = {"eliminado": "ya sin opción de playoffs", "fijo": "con su lugar en la tabla ya decidido",
              "1.º seguro": "con el 1.er lugar de su conferencia asegurado"}


def pct(x):
    return f"{round(float(x) * 100):.0f}%"


def get_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
        return json.loads(r.read().decode("utf-8"))


def lesiones(s):
    """{abreviatura: [(orden, estado, nombre, posición, parte)]} del reporte de ESPN."""
    if s in NCAA or s in BEIS:
        return None
    try:
        js = get_json(f"https://site.api.espn.com/apis/site/v2/sports/{ESPN[s]}/injuries")
    except Exception as e:  # noqa: BLE001
        print(f"  {s}: sin reporte de lesiones ({e})")
        return None
    por_id = {str(v["id"]): k for k, v in espn_teams(s).items()}
    out = {}
    for t in js.get("injuries", []):
        abr = por_id.get(str(t.get("id")))
        if not abr:
            continue
        lst = []
        for x in t.get("injuries", []):
            st = x.get("status", "")
            if st not in ESTADO or (s == "nfl" and st == "Injured Reserve"):
                continue                     # en la NFL la lista de lesionados es larga y ya no juegan
            o, txt = ESTADO[st]
            det = (x.get("details") or {}).get("type") or ""
            parte = PARTE.get(det.lower(), det.lower()) if det else ""
            a = x.get("athlete", {})
            lst.append((o, txt, a.get("displayName", "?"), (a.get("position") or {}).get("abbreviation", ""), parte))
        out[abr] = sorted(lst)
    return out


def texto_bajas(nombre, lst, n=5):
    if not lst:
        return f"{nombre}: sin bajas reportadas."
    grupos = {}
    for o, txt, nm, pos, parte in lst[:n]:
        grupos.setdefault((o, txt), []).append(f"{nm}" + (f" ({pos}" + (f", {parte})" if parte else ")") if pos else (f" ({parte})" if parte else "")))
    partes = [f"{txt} " + ", ".join(v) for (o, txt), v in sorted(grupos.items())]
    extra = f" y {len(lst) - n} más" if len(lst) > n else ""
    return f"{nombre}: " + "; ".join(partes) + extra + "."


def racha_txt(r):
    """'G3' -> ('G', 3)."""
    if not r or not isinstance(r, str) or len(r) < 2:
        return None, 0
    try:
        return r[0], int(r[1:])
    except ValueError:
        return None, 0


def forma_txt(forma):
    if not forma:
        return ""
    g = forma.count("G")
    return f"ganó {g} de sus últimos {len(forma)}"


def local_visita(dfp, season, t):
    d = dfp[(dfp.season == season) & (dfp.stype == "reg")]
    h, a = d[d.home == t], d[d.away == t]
    return f"{int((h.hp > h.ap).sum())}-{int((h.hp < h.ap).sum())}", f"{int((a.ap > a.hp).sum())}-{int((a.ap < a.hp).sum())}"


def previos(dfp, season, h, a, H, A):
    d = dfp[(dfp.season == season) & (((dfp.home == h) & (dfp.away == a)) | ((dfp.home == a) & (dfp.away == h)))]
    if d.empty:
        return ""
    g = d.iloc[-1]
    gan = H if (g.home == h) == (g.hp > g.ap) else A
    mx, mn = int(max(g.hp, g.ap)), int(min(g.hp, g.ap))
    extra = f" ({len(d)}.º cruce de la temporada)" if len(d) > 1 else ""
    return f" Último cruce, el {g.date.day} de {MES[g.date.month]}: ganó {gan} {mx}-{mn}{extra}."


MES = {1: "enero", 2: "febrero", 3: "marzo", 4: "abril", 5: "mayo", 6: "junio", 7: "julio", 8: "agosto",
       9: "septiembre", 10: "octubre", 11: "noviembre", 12: "diciembre"}


def descanso_txt(s, r):
    if r is None or pd.isna(r) or r > 30:
        return ""
    r = int(r)
    if s in BEIS:   # en el beisbol se juega casi a diario: solo se menciona un descanso largo
        return f"llega con {r - 1} días sin jugar" if r >= 3 else ""
    if s in ("nba", "nhl", "ncaam", "ncaaw") and r == 1:
        return "jugó ayer (segundo juego en dos días)"
    if s == "nfl" and 12 <= r <= 20:
        return "viene de su semana libre"
    if s == "nfl" and r <= 5:
        return "juega con semana corta"
    return f"{r} días de descanso"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hoy")
    a = ap.parse_args()
    hoy = pd.Timestamp(a.hoy) if a.hoy else pd.Timestamp.today().normalize()
    juegos = json.loads((OUT / "juegos.json").read_text(encoding="utf-8"))
    pos = json.loads((OUT / "posiciones.json").read_text(encoding="utf-8"))
    rk = json.loads((OUT / "ranking.json").read_text(encoding="utf-8"))
    mg = json.loads((OUT / "margenes.json").read_text(encoding="utf-8"))
    posd = {(r["liga"], r["abr"]): r for r in pos}
    rkd = {(r["liga"], r["equipo"]): r for r in rk}
    n_rank = {lg: sum(1 for r in rk if r["liga"] == lg) for lg in LIGA.values()}
    filas, claves = [], []
    for liga in ORDEN:
        s = INV[liga]
        js = sorted([g for g in juegos if g["liga"] == liga], key=lambda g: (g.get("inicio") or g["fecha"], g["id"]))
        if not js:
            continue
        dfp = played(load(s))
        season = dfp.season.max()
        les = lesiones(s)
        u = UNIDAD[s]
        K = HOLGADO[s]
        umbral = PAREJO.get(s, 0.58)
        filas_liga = []
        for g in js:
            H, A, h, v = g["local"], g["visitante"], g["local_abr"], g["visita_abr"]
            p = float(g["p_local"])
            fav, dog = (H, A) if p >= .5 else (A, H)
            fa, da = (h, v) if p >= .5 else (v, h)
            pf, pd_ = max(p, 1 - p), min(p, 1 - p)
            rH, rA = rkd.get((liga, h), {}), rkd.get((liga, v), {})
            sH, sA = posd.get((liga, h), {}), posd.get((liga, v), {})
            dH, dA = descanso_txt(s, g.get("descanso_local")), descanso_txt(s, g.get("descanso_visita"))
            b2b = [n for n, r in ((H, g.get("descanso_local")), (A, g.get("descanso_visita")))
                   if s not in BEIS and r is not None and not pd.isna(r) and ((s != "nfl" and r == 1) or (s == "nfl" and r <= 5))]
            lH, lA = (les or {}).get(h, []), (les or {}).get(v, [])
            fuera = lambda lst: [x for x in lst if x[0] <= 1]

            # ---------------------------- contexto ---------------------------- #
            def equipo(nm, ab, st, r, desc, local):
                trozos = []
                rec = st.get("conf_rec") if s in NCAA else None
                if s in NCAA:
                    base = f"{nm} ({r.get('record') or '0-0'}, {r.get('rank_poder', '—')}º de {n_rank[liga]} en el ranking de poder)"
                elif s == "nhl":
                    base = f"{nm} ({st.get('g', 0)}-{st.get('p', 0) - st.get('otl', 0)}-{st.get('otl', 0)}, {st.get('pts', 0)} pts, {st.get('pos', '—')}º de la división {str(st.get('grupo', '')).split(' ', 1)[-1]})"
                else:
                    grupo = st.get("grupo", "")
                    base = f"{nm} ({r.get('record') or st.get('g', 0)}, {st.get('pos', '—')}º {'del' if grupo.startswith('Conferencia') else 'de la'} {grupo.replace('Conferencia ', '')})"
                f_ = forma_txt(st.get("forma"))
                if f_:
                    trozos.append(f_)
                t_, n_ = racha_txt(r.get("racha"))
                if n_ >= 3:
                    trozos.append(f"suma {n_} {'victorias' if t_ == 'G' else 'derrotas'} seguidas")
                lv = local_visita(dfp, season, ab)
                trozos.append(f"{'en casa va' if local else 'de visita va'} {lv[0] if local else lv[1]}")
                if desc:
                    trozos.append(desc)
                if rec and rec != "0-0":
                    trozos.append(f"{rec} en su conferencia")
                mot = g.get("motivacion_local" if local else "motivacion_visita")
                if mot:
                    trozos.append(ESTADO_TXT.get(mot, mot))
                return base + ": " + ", ".join(trozos) + "."

            contexto = equipo(H, h, sH, rH, dH, True) + " " + equipo(A, v, sA, rA, dA, False) + \
                previos(dfp, season, h, v, H, A).rstrip()
            if s == "nfl" or s == "nhl":
                cH, dvH = conf_div(s, h)
                cA, dvA = conf_div(s, v)
                if dvH and dvH == dvA:
                    contexto += " Es duelo divisional: pesa doble en la pelea por el título de la división."
            elif s in NCAA and conf_div(s, h)[0] and conf_div(s, h)[0] == conf_div(s, v)[0]:
                contexto += f" Juego de conferencia ({conf_div(s, h)[0]}): cuenta para la tabla."

            # ----------------------------- bajas ----------------------------- #
            if les is None:
                bajas = "La NCAA no publica un reporte oficial de lesiones; revisa las alineaciones antes del juego." \
                    if s in NCAA else "La liga no publica un reporte de lesiones; revisa el abridor y los refuerzos antes del juego." \
                    if s in ("lmp", "lmb") else "Sin reporte de lesiones disponible."
            else:
                bajas = texto_bajas(H, lH) + " " + texto_bajas(A, lA) + \
                    " El modelo no ajusta por bajas: si falta una figura, la probabilidad real cambia."

            # ---------------------------- lectura ---------------------------- #
            pe, pr = float(g["p_elo_local"]), float(g["p_ratings_local"])
            pe_f, pr_f = (pe, pr) if p >= .5 else (1 - pe, 1 - pr)
            rf, rd = rkd.get((liga, fa), {}), rkd.get((liga, da), {})
            lect = [f"El modelo da {pct(pf)} a {fav} y espera un {round(g['pts_local'])}-{round(g['pts_visita'])} "
                    f"(local-visita), {g['total']:g} {u} en total."]
            if abs(pe_f - pr_f) >= 0.10:
                lect.append(f"Sus dos partes no coinciden: Elo le da {pct(pe_f)} y ataque/defensa {pct(pr_f)}, "
                            f"así que la confianza es menor de lo que parece.")
            else:
                lect.append(f"Elo ({pct(pe_f)}) y ataque/defensa ({pct(pr_f)}) coinciden.")
            if rf.get("rank_poder") and rd.get("rank_poder"):
                lect.append(f"En el ranking de poder {fav} es {rf['rank_poder']}º (neto {rf.get('neto', 0):+.1f}) "
                            f"y {dog} {rd['rank_poder']}º ({rd.get('neto', 0):+.1f}).")
            if g.get("p_mercado_local") is not None:
                pm = float(g["p_mercado_local"])
                pm_f = pm if p >= .5 else 1 - pm
                dif = pf - pm_f
                lect.append(f"El mercado le da {pct(pm_f)}" + (" y el modelo coincide." if abs(dif) < .03 else
                            f": el modelo lo ve {'más' if dif > 0 else 'menos'} fuerte ({abs(dif) * 100:.0f} pts)."))
            if g.get("rec_mercado"):
                lect.append(f"Recomendación del día: {g['rec_mercado']} ({pct(g['rec_prob'])}).")
            lectura = " ".join(lect)

            # ----------------------------- riesgo ---------------------------- #
            ries = [f"Que gane {dog} ({pct(pd_)})"]
            if s in ("nhl",) + BEIS:
                p1 = sum(float(x["prob"]) for x in mg if x["id"] == g["id"] and x["rango"].endswith(" por 1"))
                ries.append(f"un juego de {'un gol' if s == 'nhl' else 'una carrera'}, que se da {pct(p1)} de las veces"
                            + (" (incluye prórroga y penales)" if s == "nhl" else ""))
            elif g.get("p_cerrado") is not None:
                ries.append(f"un final apretado: {pct(g['p_cerrado'])} de que se decida por {K} o menos")
            fav_b2b = (fav in b2b)
            if fav_b2b:
                ries.append(f"el cansancio de {fav}, que juega con poco descanso")
            nf = len(fuera(lH if fa == h else lA))
            if nf:
                ries.append(f"las {nf} baja{'s' if nf > 1 else ''} de {fav}, que el modelo no ve")
            riesgo = ries[0] + (", " + ", ".join(ries[1:-1]) + (" y " if len(ries) > 2 else "") + ries[-1]
                                if len(ries) > 1 else "") + "."
            riesgo = riesgo.replace(", y ", " y ")

            # ---------------------------- titular ---------------------------- #
            tH, nH = racha_txt(rH.get("racha"))
            tA, nA = racha_txt(rA.get("racha"))
            if g.get("motivacion_local") or g.get("motivacion_visita"):
                quien = H if g.get("motivacion_local") else A
                titular = f"{quien} ya no se juega nada"
            elif len(b2b) == 1:
                titular = f"{b2b[0]} llega con poco descanso"
            elif pf < umbral:
                titular = f"Duelo parejo: ninguno pasa de {pct(pf)}"
            elif max(nH if tH == "G" else 0, nA if tA == "G" else 0) >= 4:
                t, n = (H, nH) if (nH if tH == "G" else 0) >= (nA if tA == "G" else 0) else (A, nA)
                titular = f"{t} va por su {n + 1}.ª victoria seguida"
            elif max(nH if tH == "P" else 0, nA if tA == "P" else 0) >= 4:
                t, n = (H, nH) if (nH if tH == "P" else 0) >= (nA if tA == "P" else 0) else (A, nA)
                titular = f"{t} busca cortar {n} derrotas seguidas"
            elif max(len(fuera(lH)), len(fuera(lA))) >= 3:
                t, n = (H, len(fuera(lH))) if len(fuera(lH)) >= len(fuera(lA)) else (A, len(fuera(lA)))
                titular = f"{t} llega con {n} bajas"
            elif pf >= 0.80:
                titular = f"{fav}, amplio favorito" + (" como visitante" if fav == A else " en casa")
            else:
                titular = f"{fav} parte con ventaja ({pct(pf)})"

            cans = "alto" if b2b else "medio" if (s != "nfl" and s not in BEIS and any(
                r is not None and not pd.isna(r) and r == 2 for r in (g.get("descanso_local"), g.get("descanso_visita")))) else "bajo"
            hora = ""
            if g.get("inicio"):
                t_ = pd.Timestamp(g["inicio"]).tz_convert("America/Mexico_City")
                hora = f"{t_:%H:%M}"
            div = (s in ("nfl", "nhl") and conf_div(s, h)[1] and conf_div(s, h)[1] == conf_div(s, v)[1]) or \
                  (s in NCAA and conf_div(s, h)[0] and conf_div(s, h)[0] == conf_div(s, v)[0])
            row = dict(tipo="partido", id=g["id"], liga=liga, liga_nombre=NOMBRE[liga], orden_liga=ORDEN.index(liga),
                       fecha=g["fecha"], hora=hora, inicio=g.get("inicio"), local=H, visitante=A,
                       p_local=round(p, 4), p_visita=round(1 - p, 4), favorito=fav, unidad=u,
                       pts_local=g["pts_local"], pts_visita=g["pts_visita"], total=g["total"],
                       linea_justa=g["linea_justa"], p_holgado=g.get("p_holgado"), holgado=K,
                       marcador=f"{round(g['pts_local'])}-{round(g['pts_visita'])}",
                       titular=titular, contexto=contexto, bajas=bajas, lectura=lectura, riesgo=riesgo,
                       cansancio=cans, parejo=bool(pf < umbral), divisional=bool(div),
                       mercado=g.get("p_mercado_local") is not None,
                       bajas_local=len(fuera(lH)), bajas_visita=len(fuera(lA)))
            filas_liga.append(row)
        filas += filas_liga

        # --------------------------- claves de la liga --------------------------- #
        cl = []

        def unicos(lst):   # series (LMP, MLB): el mismo duelo varios días seguidos cuenta una vez
            vistos, out = set(), []
            for r in lst:
                k = (r["local"], r["visitante"])
                if k not in vistos:
                    vistos.add(k)
                    out.append(r)
            return out
        top = unicos(sorted(filas_liga, key=lambda r: -max(r["p_local"], r["p_visita"])))[:3]
        rival = lambda r: r["visitante"] if r["favorito"] == r["local"] else r["local"]
        cl.append(("Los más claros", ", ".join(f"{r['favorito']} ante {rival(r)} ({pct(max(r['p_local'], r['p_visita']))})"
                                                for r in top) + "."))
        par = unicos([r for r in filas_liga if r["parejo"]])
        if par:
            cl.append(("Sin favorito claro", ", ".join(f"{r['visitante']} en {r['local']}" for r in par[:6])
                       + (f" y {len(par) - 6} más" if len(par) > 6 else "") + f": ninguno pasa de {pct(umbral)}."))
        if les:
            mas = sorted({(len(fuera(v)), k) for k, v in les.items() if fuera(v)}, reverse=True)[:4]
            nm = {}
            for gg in js:
                nm[gg["local_abr"]], nm[gg["visita_abr"]] = gg["local"], gg["visitante"]
            mas = [(n, k) for n, k in mas if k in nm]
            if mas:
                cl.append(("Más bajas", ", ".join(f"{nm[k]} ({n} fuera o en duda seria)" for n, k in mas)
                           + ". El modelo no las descuenta."))
        cans = [r for r in filas_liga if r["cansancio"] == "alto"]
        if cans:
            cl.append(("Poco descanso", f"{len(cans)} juego{'s' if len(cans) > 1 else ''} con un equipo que juega "
                       + ("con semana corta" if s == "nfl" else "dos días seguidos") + ": "
                       + ", ".join(f"{r['visitante']} en {r['local']}" for r in cans[:5]) + "."))
        rach = sorted(((racha_txt(r.get("racha"))[1], r["nombre"]) for r in rk
                       if r["liga"] == liga and racha_txt(r.get("racha"))[0] == "G"), reverse=True)[:3]
        if rach and rach[0][0] >= 3:
            cl.append(("En racha", ", ".join(f"{nm_} ({n} seguidas)" for n, nm_ in rach if n >= 3) + "."))
        if any(g.get("dif_mercado") is not None for g in js):   # NFL, NBA, NHL y MLB con momios
            dm = sorted([g for g in js if g.get("dif_mercado") is not None], key=lambda g: -abs(float(g["dif_mercado"])))[:3]
            if dm:
                cl.append(("El modelo frente al mercado", ", ".join(
                    f"{g['visitante']} en {g['local']} ({float(g['dif_mercado']) * 100:+.0f} pts al local)" for g in dm)
                    + ". En las pruebas el mercado de cierre acierta más; el pronóstico ya se mezcla con él."))
        for k, (t, d) in enumerate(cl):
            claves.append(dict(tipo="clave", liga=liga, orden=k, titulo=t, texto=d))
        print(f"{liga}: {len(filas_liga)} análisis, {len(cl)} claves, bajas {'sí' if les else 'no'}")
    claves.insert(0, dict(tipo="clave", liga=None, orden=-1, titulo="Cómo leerlo",
                          texto=f"Análisis escrito con los datos al {hoy.day} de {MES[hoy.month]}: tabla, racha, descanso, "
                                "enfrentamientos previos, el modelo y las bajas del reporte de ESPN. Las bajas cambian "
                                "hasta poco antes del juego. Son probabilidades, no consejos de apuesta."))
    out = claves + filas
    (OUT / "analisis.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
    print(f"  analisis.json: {len(out)} filas, {(OUT / 'analisis.json').stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
