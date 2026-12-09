#!/usr/bin/env python3
"""Datos para los menús del dashboard NBA · NFL · MLB (mismos menús que «Pronósticos de Fútbol»):
mercados.json (opciones por juego y recomendación diaria), posiciones.json, dia.json y semana.json
(pronóstico vs resultado), logos.json (escudos y color de ESPN) y hora de inicio en juegos.json.
Guarda además lo publicado en registro_pronosticos.csv para evaluar después lo realmente publicado.

    python deportes/deportes_menus.py [--hoy 2026-11-06] [--sin-logos]
Correr después de deportes_export.py.
"""
import argparse
import base64
import json
import math
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

AQUI = Path(__file__).resolve().parent
os.environ.setdefault("DEPORTES_DATA_DIR", str(AQUI.parent / "deportes_data"))
sys.path.insert(0, str(Path.home() / ".claude/skills/deportes-predictor/scripts"))
sys.path.insert(0, str(AQUI))

from common import american_to_decimal, cfg, load, no_vig, norm_txt, played, team_label  # noqa: E402
from models import Elo, Outcome, Ratings, ensemble  # noqa: E402
from teams import tabla  # noqa: E402
from deportes_export import DEPORTES, DIAS_NCAA, GOLES, MLB_DIV, NBA_ESTE, NCAA, NFL_DIV, NHL_DIV, conf_div  # noqa: E402
import confianza  # noqa: E402
import jugadores  # noqa: E402
import motivacion  # noqa: E402
import nucleo  # noqa: E402

OUT = AQUI / "dashboard_datos"
REG = AQUI / "registro_pronosticos.csv"
LIGA = {"nba": "NBA", "nfl": "NFL", "nhl": "NHL", "mlb": "MLB", "lmp": "LMP", "lmb": "LMB", "ncaam": "NCAAM", "ncaaw": "NCAAW"}
ESPN = {"nba": "basketball/nba", "nfl": "football/nfl", "mlb": "baseball/mlb", "nhl": "hockey/nhl",
        "ncaam": "basketball/mens-college-basketball", "ncaaw": "basketball/womens-college-basketball"}
# en la NCAA el scoreboard sin grupo solo trae los juegos destacados
SB_EXTRA = {"ncaam": "&groups=50&limit=500", "ncaaw": "&groups=50&limit=500"}
UA = {"User-Agent": "Mozilla/5.0 (pronosticos-dashboard)"}
VERDE, AMBAR = "#13624f", "#d9932b"
# correcciones de calibración por liga y mercado (calibracion_mercados.py, walk-forward de deportes_wf.py)
CORR_F = AQUI / "_calib" / "correcciones.json"
CORR = ({} if os.environ.get("DEPORTES_SIN_CORRECCION") or not CORR_F.exists()
        else json.loads(CORR_F.read_text(encoding="utf-8")).get("ligas", {}))


def lado(code):
    """+1 para el primer lado de un par (local, más, sí, par), −1 para el otro y 0 si no forma par: así la
    corrección conserva que las dos opciones sumen 1."""
    k = code.split(":")
    if k[0] == "hc":   # 9-dic-2026: lado que da la línea (−1.5, −5.5…) frente al que la recibe
        x = float(k[2])
        return 1 if (k[1] == "L" and x < 0) or (k[1] == "V" and x > 0) else -1
    if k[0] in ("ml", "r3", "ot", "ba", "pi"):
        return 1 if k[1] in ("L", "S", "P") else -1
    if k[0] == "tot":
        return 1 if k[1] == "O" else -1
    if k[0] in ("pts", "eq"):
        return 1 if k[2] == "O" else -1
    return 0


def corregir_filas(s, rows):
    """q = sigmoide(a·logit(p) + lado·b) en los mercados donde la corrección mejoró fuera de muestra."""
    c = CORR.get(LIGA[s]) or {}
    if not c:
        return rows
    for r in rows:
        ab = c.get(r["grupo"])
        if not ab or r["prob"] is None or r.get("_corregida"):
            continue
        r["_corregida"] = True   # una sola vez (evaluar ya corrige antes de elegir la recomendación)
        p = min(max(float(r["prob"]), 1e-4), 1 - 1e-4)
        sg = lado(r["code"]) or 1
        r["prob"] = float(1 / (1 + math.exp(-(ab[0] * math.log(p / (1 - p)) + sg * ab[1]))))
    return rows


def r4(x, nd=4):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), nd)


def get_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def get_bytes(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        return r.read()


# --------------------------- equipos de ESPN ---------------------------------- #
def espn_teams(s):
    """{abreviatura nuestra: {id, logo, color}} emparejando por nombre."""
    if s not in ESPN:   # LMP: ESPN no la cubre
        return {}
    if s in NCAA:   # lista de la División I que guarda fetch_data.py
        e = pd.read_csv(Path(os.environ["DEPORTES_DATA_DIR"]) / f"{s.upper()}_equipos.csv", dtype=str)
        return {r.abr: dict(id=r.id, espn=r.abr.split("-")[0], color="#777777", logo=r.logo) for r in e.itertuples()}
    try:
        d = get_json(f"https://site.api.espn.com/apis/site/v2/sports/{ESPN[s]}/teams")
    except Exception as e:  # noqa: BLE001
        print(f"  {s}: sin equipos de ESPN ({e})")
        return {}
    teams = [t["team"] for t in d["sports"][0]["leagues"][0]["teams"]]
    out = {}
    for abbr, names in tabla(s).items():
        keys = {norm_txt(n) for n in names}
        for t in teams:
            cand = {norm_txt(t.get(k, "")) for k in ("displayName", "shortDisplayName", "name", "nickname", "abbreviation")}
            if keys & cand:
                out[abbr] = dict(id=t["id"], espn=t["abbreviation"], color="#" + t.get("color", "777777"),
                                 logo=(t.get("logos") or [{}])[0].get("href"))
                break
    return out


def logos(sports):
    rows = []
    for s in sports:
        et = espn_teams(s)
        for abbr, t in et.items():
            src = None
            if t.get("logo"):
                path = t["logo"].split("espncdn.com")[-1]
                try:
                    png = get_bytes(f"https://a.espncdn.com/combiner/i?img={path}&h=96&w=96")
                    src = "data:image/png;base64," + base64.b64encode(png).decode()
                except Exception:  # noqa: BLE001
                    pass
            rows.append(dict(liga=LIGA[s], equipo=team_label(abbr, s), abr=abbr, color=t["color"], logo=src))
        print(f"  logos {s}: {sum(1 for r in rows if r['liga'] == LIGA[s] and r['logo'])}")
    return rows


STATSAPI = {"lmp": (17, 132), "lmb": (23, 125)}   # (sportId, leagueId) en la MLB Stats API


def horas_lmp(fechas, s="lmp"):
    """LMP y LMB: hora de inicio desde la MLB Stats API."""
    out = {}
    if not fechas:
        return out
    a, b = min(fechas), max(fechas)
    try:
        sp, lg = STATSAPI[s]
        d = get_json(f"https://statsapi.mlb.com/api/v1/schedule?sportId={sp}&leagueId={lg}&startDate={a}&endDate={b}&hydrate=team")
    except Exception:  # noqa: BLE001
        return out
    for day in d.get("dates", []):
        for gm in day.get("games", []):
            t = gm["teams"]
            fix = {"SLW": "SLT"}
            k = (gm["officialDate"], fix.get(t["home"]["team"].get("abbreviation"), t["home"]["team"].get("abbreviation")),
                 fix.get(t["away"]["team"].get("abbreviation"), t["away"]["team"].get("abbreviation")))
            out.setdefault(k, gm.get("gameDate"))
    return out


def horas(s, fechas, et):
    """{(fecha, local, visita): ISO UTC} desde el scoreboard de ESPN."""
    if s in STATSAPI:
        return horas_lmp(sorted(set(fechas)), s)
    inv = {v["espn"]: k for k, v in et.items()}
    out = {}
    for f in sorted(set(fechas)):
        try:
            d = get_json(f"https://site.api.espn.com/apis/site/v2/sports/{ESPN[s]}/scoreboard?dates={f.replace('-', '')}{SB_EXTRA.get(s, '')}")
        except Exception:  # noqa: BLE001
            continue
        for ev in d.get("events", []):
            comp = ev["competitions"][0]
            side = {c["homeAway"]: inv.get(c["team"]["abbreviation"]) for c in comp["competitors"]}
            out[(f, side.get("home"), side.get("away"))] = ev["date"]
    return out


# ----------------------------- frecuencias base ------------------------------- #
class Base:
    """Frecuencia histórica de cada selección en la liga (dos últimas temporadas)."""

    def __init__(self, dfp):
        d = dfp[dfp.season >= dfp.season.max() - 1]
        self.m = (d.hp - d.ap).to_numpy(float)
        self.t = (d.hp + d.ap).to_numpy(float)
        self.h = d.hp.to_numpy(float)
        self.a = d.ap.to_numpy(float)
        ot = pd.to_numeric(d["ot"], errors="coerce") if "ot" in d else pd.Series(dtype=float)
        self.ot = ot.to_numpy(float) if ot.notna().mean() > .9 else None   # NHL trae la prórroga; NFL no

    def p(self, x):
        return float(np.mean(x))


def seleccion(code, o, p, sdt, mh, ma):
    """Probabilidad del modelo de una selección codificada."""
    k = code.split(":")
    if k[0] == "ml":
        return p if k[1] == "L" else 1 - p
    if k[0] == "hc":                       # hándicap del lado indicado, línea del local
        L = float(k[2]); pc, push = o.cover(L)
        return pc if k[1] == "L" else 1 - pc - push
    if k[0] == "tot":
        L = float(k[2]); po, push = o.over(L)
        return po if k[1] == "O" else 1 - po - push
    if k[0] == "pts":
        N, mu = float(k[3]), (mh if k[1] == "L" else ma)
        po = 1 - norm.cdf(N, mu, sdt)
        return po if k[2] == "O" else 1 - po
    if k[0] == "mg":
        lo, hi = float(k[2]), float(k[3])
        mm = np.arange(-90, 91)
        pmf = norm.cdf(mm + .5, o.margin, o.sm) - norm.cdf(mm - .5, o.margin, o.sm)
        pos, neg = pmf * (mm > 0), pmf * (mm < 0)
        pos, neg = pos / pos.sum() * p, neg / neg.sum() * (1 - p)
        if k[1] == "L":
            return float(pos[(mm >= lo) & (mm <= hi)].sum())
        return float(neg[(-mm >= lo) & (-mm <= hi)].sum())
    raise ValueError(code)


def base_de(code, B):
    k = code.split(":")
    if k[0] == "ml":
        return B.p(B.m > 0) if k[1] == "L" else B.p(B.m < 0)
    if k[0] == "hc":
        L = float(k[2])
        return B.p(B.m + L > 0) if k[1] == "L" else B.p(B.m + L < 0)
    if k[0] == "tot":
        L = float(k[2])
        return B.p(B.t > L) if k[1] == "O" else B.p(B.t < L)
    if k[0] == "pts":
        x, N = (B.h if k[1] == "L" else B.a), float(k[3])
        return B.p(x > N) if k[2] == "O" else B.p(x < N)
    if k[0] == "mg":
        lo, hi = float(k[2]), float(k[3])
        x = B.m if k[1] == "L" else -B.m
        return B.p((x >= lo) & (x <= hi))
    raise ValueError(code)


def acierto(code, hp, ap):
    k = code.split(":")
    m, t = hp - ap, hp + ap
    if k[0] == "ml":
        return int(m > 0) if k[1] == "L" else int(m < 0)
    if k[0] == "hc":
        v = m + float(k[2])
        return None if v == 0 else int(v > 0) if k[1] == "L" else int(v < 0)
    if k[0] == "tot":
        L = float(k[2])
        return None if t == L else int(t > L) if k[1] == "O" else int(t < L)
    if k[0] == "pts":
        x, N = (hp if k[1] == "L" else ap), float(k[3])
        return int(x > N) if k[2] == "O" else int(x < N)
    if k[0] == "mg":
        x = m if k[1] == "L" else -m
        return int(float(k[2]) <= x <= float(k[3]))


def acierto_todo(code, hp, ap, ot=None):
    """Como acierto(), también para los mercados extra de NFL y NHL; None si no se puede saber
    (push, o falta saber si hubo prórroga)."""
    k = code.split(":")
    if k[0] in ("ml", "hc", "tot", "pts", "mg"):
        return acierto(code, hp, ap)
    m, t = hp - ap, hp + ap
    if k[0] == "r3":      # al final del tiempo regular: si hubo prórroga, era empate
        if ot is None:
            return None
        return int(ot) if k[1] == "E" else int(not ot and (m > 0 if k[1] == "L" else m < 0))
    if k[0] == "ot":
        return None if ot is None else int(ot) if k[1] == "S" else int(not ot)
    if k[0] == "dc":
        if ot is None:
            return None
        return int(not ot) if k[1] == "LV" else int(ot or (m > 0 if k[1] == "LE" else m < 0))
    if k[0] == "ba":
        return int(hp > 0 and ap > 0) if k[1] == "S" else int(hp == 0 or ap == 0)
    if k[0] == "eq":
        x, N = (hp if k[1] == "L" else ap), float(k[3])
        return int(x > N) if k[2] == "O" else int(x < N)
    if k[0] == "wt":
        L = float(k[3])
        return int((m > 0 if k[1] == "L" else m < 0) and (t > L if k[2] == "O" else t < L))
    if k[0] == "pi":
        return int(t % 2 == 0) if k[1] == "P" else int(t % 2 == 1)
    if k[0] == "cs":
        return int(hp == int(k[1]) and ap == int(k[2]))
    return None


def prorroga(g):
    v = pd.to_numeric(getattr(g, "ot", None), errors="coerce")
    return None if pd.isna(v) else bool(v)


def half(x):
    return math.floor(x) + .5


def opciones(s, g, o, p, rm, B):
    """Lista de (grupo, etiqueta, code, cuota_mercado) de un juego."""
    H, A = team_label(g.home, s), team_label(g.away, s)
    unit = {"mlb": "carreras", "lmp": "carreras", "lmb": "carreras", "nhl": "goles"}.get(s, "puntos")
    ops = [("Ganador", f"Gana {H}", "ml:L", american_to_decimal(g.ml_home) if pd.notna(g.ml_home) else None),
           ("Ganador", f"Gana {A}", "ml:V", american_to_decimal(g.ml_away) if pd.notna(g.ml_away) else None)]
    step = {"nba": 4, "nfl": 3, "mlb": 1, "lmp": 1, "lmb": 1, "nhl": 1, "ncaam": 4, "ncaaw": 4}[s]
    fair = round(-o.margin * 2) / 2
    b0 = fair if fair != int(fair) else fair - .5        # líneas .5: sin empate (push)
    lines = {b0 - step, b0, b0 + step}
    if s in GOLES:
        lines = {-1.5, 1.5}
    if pd.notna(g.spread):
        lines.add(float(g.spread))
    for L in sorted(lines):
        ops.append(("Hándicap", f"{H} {L:+g}", f"hc:L:{L:g}", None))
        ops.append(("Hándicap", f"{A} {-L:+g}", f"hc:V:{L:g}", None))
    tstep = {"nba": 5, "nfl": 3.5, "mlb": 1, "lmp": 1, "lmb": 1, "nhl": 1, "ncaam": 5, "ncaaw": 5}[s]
    tl = {half(o.total - tstep), half(o.total), half(o.total + tstep)}
    if pd.notna(g.total_line):
        tl.add(float(g.total_line))
    for L in sorted(tl):
        ops.append((f"Total de {unit}", f"Más de {L:g}", f"tot:O:{L:g}", None))
        ops.append((f"Total de {unit}", f"Menos de {L:g}", f"tot:U:{L:g}", None))
    if s not in GOLES:
        for side, nm, mu in (("L", H, o.mh), ("V", A, o.ma)):
            for N in (half(mu - step), half(mu + step)):
                ops.append((f"{unit.capitalize()} por equipo", f"{nm}: más de {N:g}", f"pts:{side}:O:{N:g}", None))
                ops.append((f"{unit.capitalize()} por equipo", f"{nm}: menos de {N:g}", f"pts:{side}:U:{N:g}", None))
        K = {"nba": (1, 5, 6, 10, 11, 999), "nfl": (1, 3, 4, 7, 8, 999)}.get(s, (1, 5, 6, 10, 11, 999))
        for side, nm in (("L", H), ("V", A)):
            for lo, hi in ((K[0], K[1]), (K[2], K[3]), (K[4], K[5])):
                lab = f"{nm} gana por {lo}+" if hi > 900 else f"{nm} gana por {lo}–{hi}"
                ops.append(("Margen", lab, f"mg:{side}:{lo}:{hi}", None))
    return ops


# ------------------- mercados extra de NFL y NHL (como en Caliente) ------------------- #
# Prórroga en la NFL (nflverse 2012-2025, 3992 juegos): 6% de los juegos; 3.3% si el favorito lo es por más de 10.
NFL_OT = lambda m: 0.06 if abs(m) <= 10 else 0.033   # noqa: E731
NHL_OT_LIGA = 0.228      # juegos de la NHL que se van a prórroga (2024-25 a 2026-27)


def final_nhl(o, p):
    """Marcador final (con prórroga/penales: +1 al ganador) a partir del tiempo regular del modelo.
    El empate del modelo se escala a la tasa real de prórroga de la liga y el resto se reparte."""
    from scipy.stats import nbinom
    i, j = np.indices(o.joint.shape)
    pe0 = float(o.joint[i == j].sum())
    # el NB independiente da ~16% de empates (prueba 2025-26/2026-27, 1598 juegos) contra 23-24% reales
    pe2 = min(max(pe0 * NHL_OT_LIGA / 0.16, 0.12), 0.34)
    # medias del tiempo regular: se quita el gol de la prórroga para que el total final siga igual
    r, k = o.model.nb_r, np.arange(o.joint.shape[0])
    mh, ma = max(o.mh - pe2 / 2, .3), max(o.ma - pe2 / 2, .3)
    J = np.outer(nbinom.pmf(k, r, r / (r + mh)), nbinom.pmf(k, r, r / (r + ma)))
    J /= J.sum()
    n = J.shape[0]
    pe = float(J[i == j].sum())
    pl, pv = float(J[i > j].sum()), float(J[i < j].sum())
    # victoria en tiempo regular coherente con P(gana) (que ya trae el mercado): el que gana la prórroga
    # es casi una moneda al aire, con algo de ventaja para el favorito
    q = 0.5 + (p - 0.5) * 0.4
    tl, tv = max(p - q * pe2, 0.01), max((1 - p) - (1 - q) * pe2, 0.01)
    J[i == j] *= pe2 / pe
    J[i > j] *= tl / pl
    J[i < j] *= tv / pv
    F = J * (i != j)
    for k in range(n - 1):
        F[k + 1, k] += J[k, k] * q
        F[k, k + 1] += J[k, k] * (1 - q)
    return J, F, pe2


def extras(s, g, o, p, H, A, B):
    """Mercados adicionales; (grupo, mercado, code, prob, base). No entran a la recomendación del día."""
    rows = []
    if s == "nfl":
        pot = NFL_OT(o.margin)
        pl_ot = 0.5 + (p - 0.5) * 0.4          # en prórroga el favorito gana algo más de la mitad
        rl, rv = p - pot * pl_ot, (1 - p) - pot * (1 - pl_ot)
        rows += [("Resultado en tiempo regular", f"Gana {H} (sin prórroga)", "r3:L", rl, None),
                 ("Resultado en tiempo regular", "Empate al final del tiempo regular", "r3:E", pot, 0.06),
                 ("Resultado en tiempo regular", f"Gana {A} (sin prórroga)", "r3:V", rv, None),
                 ("¿Habrá prórroga?", "Sí hay prórroga", "ot:S", pot, 0.06),
                 ("¿Habrá prórroga?", "No hay prórroga", "ot:N", 1 - pot, 0.94)]
        L = half(o.total)
        po = o.over(L)[0]
        for side, nm, pw in (("L", H, p), ("V", A, 1 - p)):
            for ou, txt, pt in (("O", "más", po), ("U", "menos", 1 - po)):
                rows.append(("Ganador y total", f"Gana {nm} y {txt} de {L:g} puntos", f"wt:{side}:{ou}:{L:g}", pw * pt, None))
        return rows
    if s != "nhl":
        return rows
    J, F, pe = final_nhl(o, p)
    i, j = np.indices(F.shape)
    rl, rv = float(J[i > j].sum()), float(J[i < j].sum())
    bot = float(np.mean(B.ot)) if B.ot is not None else NHL_OT_LIGA
    rows += [("Resultado en tiempo regular", f"Gana {H} en tiempo regular", "r3:L", rl, None),
             ("Resultado en tiempo regular", "Empate al final del 3.er periodo", "r3:E", pe, bot),
             ("Resultado en tiempo regular", f"Gana {A} en tiempo regular", "r3:V", rv, None),
             ("Doble oportunidad (tiempo regular)", f"{H} o empate", "dc:LE", rl + pe, None),
             ("Doble oportunidad (tiempo regular)", f"{A} o empate", "dc:VE", rv + pe, None),
             ("Doble oportunidad (tiempo regular)", f"{H} o {A} (sin empate)", "dc:LV", rl + rv, 1 - bot),
             ("¿Habrá prórroga?", "Sí hay prórroga", "ot:S", pe, bot),
             ("¿Habrá prórroga?", "No hay prórroga", "ot:N", 1 - pe, 1 - bot)]
    ba = float(F[(i > 0) & (j > 0)].sum())
    rows += [("Ambos anotan", "Ambos equipos anotan: sí", "ba:S", ba, B.p((B.h > 0) & (B.a > 0))),
             ("Ambos anotan", "Ambos equipos anotan: no", "ba:N", 1 - ba, B.p((B.h == 0) | (B.a == 0)))]
    for side, nm, ax, xs in (("L", H, 1, B.h), ("V", A, 0, B.a)):
        marg = F.sum(axis=ax)
        k = np.arange(len(marg))
        mu = float((marg * k).sum())
        for N in sorted({half(mu - 1), half(mu)}):
            if N < 0:
                continue
            pov = float(marg[k > N].sum())
            rows.append(("Goles por equipo (con prórroga)", f"{nm}: más de {N:g} goles", f"eq:{side}:O:{N:g}", pov, B.p(xs > N)))
            rows.append(("Goles por equipo (con prórroga)", f"{nm}: menos de {N:g} goles", f"eq:{side}:U:{N:g}", 1 - pov, B.p(xs < N)))
    tot = i + j
    L = half(o.total)
    for side, nm, msk in (("L", H, i > j), ("V", A, i < j)):
        for ou, txt, mt in (("O", "más", tot > L), ("U", "menos", tot < L)):
            rows.append(("Ganador y total", f"Gana {nm} y {txt} de {L:g} goles", f"wt:{side}:{ou}:{L:g}", float(F[msk & mt].sum()), None))
    par = float(F[tot % 2 == 0].sum())
    rows += [("Total de goles par o impar", "Total par", "pi:P", par, B.p((B.h + B.a) % 2 == 0)),
             ("Total de goles par o impar", "Total impar", "pi:I", 1 - par, B.p((B.h + B.a) % 2 == 1))]
    top = sorted(((F[a, b], a, b) for a in range(10) for b in range(10) if a != b), reverse=True)[:6]
    for pr, a, b in top:
        rows.append(("Marcador exacto (con prórroga)", f"{H} {a} – {b} {A}", f"cs:{a}:{b}", float(pr), B.p((B.h == a) & (B.a == b))))
    return rows


def evaluar(s, g, rm, el, w, B, est=None):
    # mismo pronóstico que juegos.json (motivación, mercado y coherencia: nucleo.py)
    R = nucleo.pronostico(s, g, rm, el, w, est)
    p, mh, ma, o = R["p"], R["mh"], R["ma"], R["o"]
    sdt = math.sqrt(rm.sigma_m ** 2 + rm.sigma_t ** 2) / 2
    rows = []
    for grupo, lab, code, cuota in opciones(s, g, o, p, rm, B):
        if s in GOLES and code.startswith(("pts", "mg")):
            continue
        if s in GOLES and code.startswith(("hc", "tot")):
            k = code.split(":")
            if k[0] == "hc":
                pc = o.cover(float(k[2]))[0]
                pr = pc if k[1] == "L" else 1 - pc
            else:
                po, push = o.over(float(k[2]))
                pr = po if k[1] == "O" else 1 - po - push
        else:
            pr = seleccion(code, o, p, sdt, mh, ma)
        rows.append(dict(grupo=grupo, mercado=lab, code=code, prob=pr, base=base_de(code, B), cuota=cuota))
    corregir_filas(s, rows)
    # 9-dic-2026: la más probable entre 55 y 85 % que supere la frecuencia de la liga (antes: la que más se apartaba
    # de la liga, que elegía donde el modelo más discrepa y prometía de más). Walk-forward nov-2024 a dic-2026
    # (prometido → real): NBA 64.1→64.9 % a 68.9→69.5 %, NHL 68.2→66.1 % a 77.4→75.2 %, MLB 63.7→61.6 % a
    # 69.6→69.0 %, NFL 61.8→62.9 % a 68.1→69.3 %, NCAAM 65.1→67.9 % a 69.7→71.8 %, NCAAW 65.9→70.9 % a
    # 69.6→73.7 %, LMP 65.1→63.0 % a 70.5→71.2 %; mejora en cada temporada por separado.
    elegibles = [r for r in rows if .55 <= r["prob"] <= .85 and r["grupo"] != "Margen"]
    sobre = [r for r in elegibles if r["base"] is not None and r["prob"] >= r["base"]]
    rec = max(sobre or elegibles, key=lambda r: r["prob"]) if elegibles else None
    for r in rows:
        r["recomendada"] = r is rec
    H, A = team_label(g.home, s), team_label(g.away, s)
    for grupo, lab, code, pr, base in extras(s, g, o, p, H, A, B):
        rows.append(dict(grupo=grupo, mercado=lab, code=code, prob=pr, base=base, cuota=None, recomendada=False))
    return p, mh, ma, o, rows, rec


# --------------------------------- posiciones --------------------------------- #
def posiciones(s, dfp):
    season = dfp.season.max()
    d = dfp[(dfp.season == season) & (dfp.stype == "reg")].sort_values("date")
    teams = sorted(set(d.home) | set(d.away))
    rows = {}
    for t in teams:
        h, a = d[d.home == t], d[d.away == t]
        res = pd.concat([pd.DataFrame({"date": h.date, "pf": h.hp, "pc": h.ap, "ot": h.get("ot", np.nan)}),
                         pd.DataFrame({"date": a.date, "pf": a.ap, "pc": a.hp, "ot": a.get("ot", np.nan)})]).sort_values("date")
        g, p, e = int((res.pf > res.pc).sum()), int((res.pf < res.pc).sum()), int((res.pf == res.pc).sum())
        forma = "".join("G" if x > y else "P" if x < y else "E" for x, y in zip(res.pf.tail(5), res.pc.tail(5)))
        cf, dv = conf_div(s, t)
        if s in NCAA and cf is None:
            continue
        rows[t] = dict(liga=LIGA[s], equipo=team_label(t, s), abr=t, conferencia=cf,
                       grupo="Liga Mexicana del Pacífico" if s == "lmp" else
                       dv if s not in ("nba",) + NCAA else f"Conferencia {cf}" if s == "nba" else cf,
                       pj=g + p + e, g=g, p=p, e=e, pct=(g + .5 * e) / max(g + p + e, 1), pf=int(res.pf.sum()), pc=int(res.pc.sum()),
                       dif=int(res.pf.sum() - res.pc.sum()), forma=forma)
        if s in NCAA:   # en la NCAA la tabla de cada conferencia se ordena por los juegos de conferencia
            hc = h[h.away.map(lambda x: conf_div(s, x)[0]) == cf]
            ac = a[a.home.map(lambda x: conf_div(s, x)[0]) == cf]
            gc_ = int((hc.hp > hc.ap).sum() + (ac.ap > ac.hp).sum())
            pc_ = int((hc.hp < hc.ap).sum() + (ac.ap < ac.hp).sum())
            rows[t].update(conf_g=gc_, conf_p=pc_, conf_pct=gc_ / (gc_ + pc_) if gc_ + pc_ else None)
        if s == "nhl":   # 2 puntos por victoria y 1 por derrota en prórroga o penales
            otl = int(((res.pf < res.pc) & (res.ot == 1)).sum())
            rows[t].update(otl=otl, pts=2 * g + otl, pct=(2 * g + otl) / max(2 * (g + p), 1))
    df = pd.DataFrame(rows.values())
    df["clave"] = df.liga + "|" + df.abr
    df["zona"], df["zona_color"] = None, None
    out = []
    for c, gc in df.groupby("conferencia"):
        gc = gc.sort_values(["pct", "dif"], ascending=False)
        if s in NCAA or s in ("lmp", "lmb"):   # LMP: puntos por vuelta; LMB: playoffs por zona; aquí solo el récord
            continue
        if s == "nhl":   # 3 primeros de cada división + 2 comodines por conferencia
            gc = gc.sort_values(["pts", "g", "dif"], ascending=False)
            top = gc.groupby("grupo").head(3).index
            df.loc[top, ["zona", "zona_color"]] = ("Playoffs", VERDE)
            df.loc[gc.drop(top).head(2).index, ["zona", "zona_color"]] = ("Comodín", AMBAR)
            continue
        if s == "nba":
            for i, idx in enumerate(gc.index):
                df.loc[idx, ["zona", "zona_color"]] = ("Playoffs", VERDE) if i < 6 else ("Play-in", AMBAR) if i < 10 else (None, None)
        else:
            lideres = gc.groupby("grupo").head(1).index
            df.loc[lideres, ["zona", "zona_color"]] = ("Líder de división", VERDE)
            resto = gc.drop(lideres).head(3).index
            df.loc[resto, ["zona", "zona_color"]] = ("Comodín", AMBAR)
    orden = ["conf_pct", "pct", "dif"] if s in NCAA else ["pts", "g", "dif"] if s == "nhl" else ["pct", "dif"]
    if s in NCAA:
        df["conf_pct"] = df["conf_pct"].fillna(-1)
    for gname, gg in df.groupby("grupo", sort=True):
        gg = gg.sort_values(orden, ascending=False).reset_index(drop=True)
        lg, lp = gg.loc[0, "g"], gg.loc[0, "p"]
        for i, r in gg.iterrows():
            r = r.to_dict()
            r["pos"] = i + 1
            r["jd"] = ((lg - r["g"]) + (r["p"] - lp)) / 2
            r["pct"] = round(r["pct"], 3)
            if "conf_pct" in r:
                r["conf_pct"] = None if r["conf_pct"] is None or r["conf_pct"] < 0 else round(r["conf_pct"], 3)
                r["conf_rec"] = f"{r['conf_g']}-{r['conf_p']}"
            out.append(r)
    return out


# ------------------------- resultados (día y semana) -------------------------- #
def resultados(s, full, desde, hasta, etiqueta, reg, w):
    dfp = played(full)
    juegos = dfp[(dfp.date >= desde) & (dfp.date <= hasta)]
    out, vistos = [], set()
    for fecha, gd in juegos.groupby("date"):
        train = dfp[dfp.date < fecha]
        if len(train) < 200:
            continue
        rm, el = Ratings(s).fit(train, ref_date=fecha), Elo(s).fit(train)
        B = Base(train)
        est = motivacion.estados_actuales(s, full, fecha)
        for g in gd.itertuples():
            gid = f"{LIGA[s].lower()}-{g.date:%Y%m%d}-{g.away}-{g.home}".lower()
            if gid in vistos:   # doble juego (LMP): se evalúa solo el primero, que es el que se publicó
                continue
            vistos.add(gid)
            p, mh, ma, o, rows, rec = evaluar(s, g, rm, el, w, B, est)
            corregir_filas(s, rows)
            ac = confianza.elegir(rows, LIGA[s])
            H, A = team_label(g.home, s), team_label(g.away, s)
            pub = reg.get(gid)
            recons = pub is None
            if pub is not None:
                p, mh, ma = float(pub["p_local"]), float(pub["pts_local"]), float(pub["pts_visita"])
                rec = dict(code=pub["rec_code"], mercado=pub["rec_mercado"], prob=float(pub["rec_prob"])) if isinstance(pub["rec_code"], str) else None
                ac = (dict(code=pub["ac_code"], mercado=pub["ac_mercado"], prob=float(pub["ac_prob"]))
                      if isinstance(pub.get("ac_code"), str) else None)   # antes del 5-dic-2026 no se publicaba
            fav_l = p >= .5
            real_l = g.hp > g.ap
            row = dict(id=gid, liga=LIGA[s], fecha=f"{g.date:%Y-%m-%d}", semana=etiqueta, partido=f"{A} @ {H}", local=H, visitante=A,
                       marcador=f"{int(g.ap)}-{int(g.hp)}", ganador_previsto=H if fav_l else A, prob_ganador_previsto=r4(max(p, 1 - p)),
                       ganador_real=H if real_l else A if g.ap > g.hp else "Empate", acierto_ganador=int(fav_l == real_l and g.hp != g.ap),
                       total_previsto=r4(mh + ma, 1), total_real=int(g.hp + g.ap), margen_previsto=r4(mh - ma, 1), margen_real=int(g.hp - g.ap),
                       rec_mercado=rec["mercado"] if rec else None, rec_prob=r4(rec["prob"]) if rec else None,
                       rec_acierto=acierto(rec["code"], g.hp, g.ap) if rec else None,
                       ac_mercado=ac["mercado"] if ac else None, ac_prob=r4(ac["prob"]) if ac else None,
                       ac_acierto=acierto_todo(ac["code"], g.hp, g.ap, prorroga(g)) if ac else None,
                       ats_pick=None, ats_acierto=None, reconstruido=recons)
            if pd.notna(g.spread):
                pick_l = (mh - ma) > -g.spread
                v = g.hp - g.ap + g.spread
                row["ats_pick"] = f"{H if pick_l else A} {(g.spread if pick_l else -g.spread):+g}"
                row["ats_acierto"] = None if v == 0 else int((v > 0) == pick_l)
            out.append(row)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hoy")
    ap.add_argument("--dias", type=int, default=7)
    ap.add_argument("--sin-logos", action="store_true")
    a = ap.parse_args()
    hoy = pd.Timestamp(a.hoy) if a.hoy else pd.Timestamp.today().normalize()
    ayer = hoy - pd.Timedelta(days=1)
    lunes = hoy - pd.Timedelta(days=hoy.weekday() + 7)
    domingo = lunes + pd.Timedelta(days=6)
    juegos = json.loads((OUT / "juegos.json").read_text(encoding="utf-8"))
    reg = pd.read_csv(REG) if REG.exists() else pd.DataFrame(columns=["id"])
    reg_prev = {r["id"]: r for r in reg.to_dict("records")}
    mercados, pos, dia, semana, nuevos, logo_rows = [], [], [], [], [], []
    ac_tarde = {}
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for s in DEPORTES:
        c = cfg(s)
        w = c["w_ratings"]
        full = load(s)
        dfp = played(full)
        rm, el = Ratings(s).fit(dfp), Elo(s).fit(dfp)
        B = Base(dfp)
        dias = min(a.dias, DIAS_NCAA) if s in NCAA else a.dias
        up = full[full.hp.isna() & (full.date >= hoy) & (full.date < hoy + pd.Timedelta(days=dias))]
        up = up.drop_duplicates(subset=["date", "home", "away"])   # doble juego: un solo pronóstico
        est = motivacion.estados_actuales(s, full, hoy)
        et = espn_teams(s)
        hrs = horas(s, [f"{d:%Y-%m-%d}" for d in up.date], et) if len(up) else {}
        props = None
        if s in jugadores.STATS and len(up):
            try:
                from deportes_analisis import lesiones
                props = jugadores.Props(s, hoy, lesiones(s))
                if not props.ok:
                    props = None
            except Exception as e:  # noqa: BLE001
                print(f"  {LIGA[s]}: sin pronósticos por jugador ({e})")
        n_props = 0
        for g in up.itertuples():
            if g.home not in rm.off or g.away not in rm.off:
                continue
            gid = f"{LIGA[s].lower()}-{g.date:%Y%m%d}-{g.away}-{g.home}".lower()
            p, mh, ma, o, rows, rec = evaluar(s, g, rm, el, w, B, est)
            corregir_filas(s, rows)
            ac = confianza.elegir(rows, LIGA[s])
            H, A = team_label(g.home, s), team_label(g.away, s)
            for r in rows:
                mercados.append(dict(sel=f"{gid}|{r['code']}", id=gid, liga=LIGA[s], fecha=f"{g.date:%Y-%m-%d}",
                                     inicio=hrs.get((f"{g.date:%Y-%m-%d}", g.home, g.away)), partido=f"{A} @ {H}",
                                     local=H, visitante=A, grupo=r["grupo"], mercado=r["mercado"], prob=r4(r["prob"]),
                                     base=r4(r["base"]), cuota_justa=r4(1 / max(r["prob"], 1e-4), 2),
                                     cuota=r4(r["cuota"], 2), recomendada=r["recomendada"]))
            if props is not None and g.date < hoy + pd.Timedelta(days=jugadores.DIAS[s]):
                for grupo, lab, code, pr, base in props.filas(g, H, A, mh, ma):
                    mercados.append(dict(sel=f"{gid}|{code}", id=gid, liga=LIGA[s], fecha=f"{g.date:%Y-%m-%d}",
                                         inicio=hrs.get((f"{g.date:%Y-%m-%d}", g.home, g.away)), partido=f"{A} @ {H}",
                                         local=H, visitante=A, grupo=grupo, mercado=lab, prob=r4(pr), base=r4(base),
                                         cuota_justa=r4(1 / max(pr, 1e-4), 2), cuota=None, recomendada=False))
                    n_props += 1
            for j in juegos:
                if j["id"] == gid:
                    j["inicio"] = hrs.get((f"{g.date:%Y-%m-%d}", g.home, g.away))
                    j["rec_mercado"] = rec["mercado"] if rec else None
                    j["rec_prob"] = r4(rec["prob"]) if rec else None
                    j["ac_sel"] = f"{gid}|{ac['code']}" if ac else None     # «Alta confianza» (confianza.py)
                    j["ac_mercado"] = ac["mercado"] if ac else None
                    j["ac_grupo"] = ac["grupo"] if ac else None
                    j["ac_prob"] = r4(ac["prob"]) if ac else None
                    j["ac_base"] = r4(ac["base"]) if ac else None
            if gid in reg_prev and ac and not isinstance(reg_prev[gid].get("ac_code"), str):
                ac_tarde[gid] = (ac["code"], ac["mercado"], r4(ac["prob"]))   # juego registrado antes de que hubiera «Alta confianza»
            if gid not in reg_prev:
                nuevos.append(dict(id=gid, liga=LIGA[s], fecha=f"{g.date:%Y-%m-%d}", local=H, visitante=A, p_local=r4(p),
                                   pts_local=r4(mh, 2), pts_visita=r4(ma, 2), rec_code=rec["code"] if rec else None,
                                   rec_mercado=rec["mercado"] if rec else None, rec_prob=r4(rec["prob"]) if rec else None,
                                   ac_code=ac["code"] if ac else None, ac_mercado=ac["mercado"] if ac else None,
                                   ac_prob=r4(ac["prob"]) if ac else None, publicado=ahora))
        pos += posiciones(s, dfp)
        dia += resultados(s, full, ayer, ayer, f"{ayer:%Y-%m-%d}", reg_prev, w)
        semana += resultados(s, full, lunes, domingo, f"{lunes:%Y-%m-%d} a {domingo:%Y-%m-%d}", reg_prev, w)
        print(f"{LIGA[s]}: {len(up)} próximos, {sum(1 for x in dia if x['liga'] == LIGA[s])} ayer, "
              f"{sum(1 for x in semana if x['liga'] == LIGA[s])} en la semana, horas {len(hrs)}"
              + (f", {n_props} opciones por jugador" if props is not None else ""), flush=True)
    if not a.sin_logos:
        logo_rows = logos(("nba", "nfl", "nhl", "mlb"))
        (OUT / "logos.json").write_text(json.dumps(logo_rows, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if ac_tarde:
        for c in ("ac_code", "ac_mercado", "ac_prob"):
            if c not in reg.columns:
                reg[c] = None
            reg[c] = reg[c].astype(object)
        for gid, (c, m, pr) in ac_tarde.items():
            reg.loc[reg.id == gid, ["ac_code", "ac_mercado", "ac_prob"]] = [c, m, pr]
    if nuevos or ac_tarde:
        pd.concat([reg, pd.DataFrame(nuevos)]).to_csv(REG, index=False)
    for k, v in dict(mercados=mercados, posiciones=pos, dia=dia, semana=semana, juegos=juegos).items():
        (OUT / f"{k}.json").write_text(json.dumps(v, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
        print(f"  {k}.json: {len(v)} filas, {(OUT / f'{k}.json').stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
