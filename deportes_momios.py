#!/usr/bin/env python3
"""Momios de ESPN para NBA, NHL y MLB: los guarda en deportes_data/MOMIOS_<LIGA>.csv y los cruza con
deportes_data/<LIGA>.csv (columnas ml_home, ml_away, spread, total_line), que nucleo.py mezcla con el
modelo según mercado_pesos.json. Correr después de fetch_data.py y deportes_completar.py (fetch_data
reescribe los CSV cada día, así que el cruce se repite cada día).

  - juegos de hoy y próximos: líneas previas del calendario diario de ESPN (DraftKings); ESPN suele
    publicarlas el mismo día del juego, así que los juegos de días siguientes quedan sin mercado.
  - juegos ya jugados (últimos --dias): línea de cierre de la API core de ESPN (un pedido por juego).

    python deportes/deportes_momios.py [--dias 3]
    python deportes/deportes_momios.py --ligas nba --desde 2024-10-22 --hasta 2025-06-25   # historial
"""
import argparse
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

AQUI = Path(__file__).resolve().parent
os.environ.setdefault("DEPORTES_DATA_DIR", str(AQUI.parent / "deportes_data"))
DATA = Path(os.environ["DEPORTES_DATA_DIR"])
sys.path.insert(0, str(Path.home() / ".claude/skills/deportes-predictor/scripts"))
sys.path.insert(0, str(AQUI))

LIGAS = {"nba": ("basketball", "nba"), "nhl": ("hockey", "nhl"), "mlb": ("baseball", "mlb")}
UA = {"User-Agent": "Mozilla/5.0 (pronosticos-dashboard)"}
COLS = ["id", "date", "home_espn", "away_espn", "ml_home", "ml_away", "spread", "total", "proveedor", "tipo", "visto"]


def get(url, intentos=4):
    for k in range(intentos):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            time.sleep(1.5 * 2 ** k)
    return None


def num(x):
    try:
        return float(str(x).replace("+", ""))
    except (TypeError, ValueError):
        return np.nan


def ml_ok(x):
    """Momio americano válido (descarta 'EVEN' raros y valores entre -100 y 100)."""
    if isinstance(x, str) and x.strip().upper() == "EVEN":
        return 100.0
    v = num(x)
    return v if np.isfinite(v) and abs(v) >= 100 else np.nan


def dia(sp, lg, d):
    """Juegos de un día: (id, completado, local, visita, momios previos del calendario o None)."""
    js = get(f"https://site.api.espn.com/apis/site/v2/sports/{sp}/{lg}/scoreboard?dates={d:%Y%m%d}&limit=300")
    if js is None:
        return None
    out = []
    for ev in js.get("events", []):
        c = ev["competitions"][0]
        t = {x["homeAway"]: x["team"]["abbreviation"] for x in c["competitors"]}
        o = (c.get("odds") or [None])[0]
        prev = None
        if o:
            m = o.get("moneyline") or {}
            pick = lambda side: ((m.get(side) or {}).get("close") or {}).get("odds") or ((m.get(side) or {}).get("open") or {}).get("odds")
            prev = dict(ml_home=ml_ok(pick("home")), ml_away=ml_ok(pick("away")), spread=num(o.get("spread")),
                        total=num(o.get("overUnder")), proveedor=(o.get("provider") or {}).get("name"))
        out.append((ev["id"], ev["status"]["type"].get("completed", False), t.get("home"), t.get("away"), prev))
    return out


def cierre(sp, lg, eid):
    js = get(f"https://sports.core.api.espn.com/v2/sports/{sp}/leagues/{lg}/events/{eid}/competitions/{eid}/odds")
    if js is None:
        return None
    for o in js.get("items", []):
        if "live" in ((o.get("provider") or {}).get("name") or "").lower():
            continue
        ho, ao = o.get("homeTeamOdds") or {}, o.get("awayTeamOdds") or {}
        ml = lambda x: ((x.get("close") or {}).get("moneyLine") or {}).get("american") or x.get("moneyLine")
        return dict(ml_home=ml_ok(ml(ho)), ml_away=ml_ok(ml(ao)), spread=num(o.get("spread")),
                    total=num(o.get("overUnder")), proveedor=(o.get("provider") or {}).get("name"))
    return {}


def actualizar(s, desde, hasta, hoy):
    sp, lg = LIGAS[s]
    f = DATA / f"MOMIOS_{s.upper()}.csv"
    cache = pd.read_csv(f, dtype={"id": str}) if f.exists() else pd.DataFrame(columns=COLS)
    cerrados = set(cache.loc[cache.tipo == "cierre", "id"].astype(str))
    dias = [desde + timedelta(days=k) for k in range((hasta - desde).days + 1)]
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda d: (d, dia(sp, lg, d)), dias))
    fallidos = [d for d, r in res if r is None]
    nuevos, por_cerrar = [], []
    ahora = pd.Timestamp.now().strftime("%Y-%m-%d %H:%M")
    for d, r in res:
        for eid, completo, h, v, prev in r or []:
            base = dict(id=str(eid), date=d.isoformat(), home_espn=h, away_espn=v, visto=ahora)
            if completo or d < hoy:
                if str(eid) not in cerrados:
                    por_cerrar.append(base)
            elif prev and np.isfinite(prev["ml_home"]) and np.isfinite(prev["ml_away"]):
                nuevos.append({**base, **prev, "tipo": "previo"})
    with ThreadPoolExecutor(6) as ex:
        cs = list(ex.map(lambda b: cierre(sp, lg, b["id"]), por_cerrar))
    sin = 0
    for b, c in zip(por_cerrar, cs):
        if c is None:              # falló la red: se reintenta en la próxima corrida
            sin += 1
            continue
        nuevos.append({**b, **{k: c.get(k, np.nan) for k in ("ml_home", "ml_away", "spread", "total", "proveedor")}, "tipo": "cierre"})
    if nuevos:
        N = pd.DataFrame(nuevos)
        cache = pd.concat([cache[~cache.id.astype(str).isin(set(N.id))], N], ignore_index=True)
        cache = cache[COLS].sort_values(["date", "id"])
        cache.to_csv(f, index=False)
    print(f"{s.upper()}: {len(nuevos)} momios nuevos ({sum(1 for n in nuevos if n['tipo'] == 'previo')} previos), "
          f"{len(fallidos)} días y {sin} juegos sin respuesta de ESPN; caché {len(cache)}", flush=True)
    return cache


def mapa_equipos(s, propios=()):
    """Abreviatura de ESPN -> la nuestra (por nombre); si ESPN usa la misma que nosotros, se toma tal cual."""
    from deportes_menus import espn_teams
    inv = {v["espn"]: k for k, v in espn_teams(s).items()}
    for t in propios:
        inv.setdefault(t, t)
    return inv


def cruzar(s, cache):
    """Escribe ml_home, ml_away, spread y total_line en deportes_data/<LIGA>.csv."""
    p = DATA / f"{s.upper()}.csv"
    df = pd.read_csv(p, low_memory=False)
    inv = mapa_equipos(s, set(df.home) | set(df.away))
    C = cache.dropna(subset=["ml_home", "ml_away"]).copy()
    C["home"], C["away"] = C.home_espn.map(inv), C.away_espn.map(inv)
    C = C.dropna(subset=["home", "away"])
    fechas = pd.to_datetime(df["date"]).dt.normalize()
    idx = {}
    for i, (d, h, a) in enumerate(zip(fechas, df.home, df.away)):
        idx.setdefault((d, h, a), []).append(i)
    n = 0
    for r in C.itertuples():
        d = pd.Timestamp(r.date)
        filas = idx.get((d, r.home, r.away)) or idx.get((d - pd.Timedelta(days=1), r.home, r.away)) or \
            idx.get((d + pd.Timedelta(days=1), r.home, r.away)) or []
        for i in filas:
            df.at[i, "ml_home"], df.at[i, "ml_away"] = r.ml_home, r.ml_away
            df.at[i, "spread"] = r.spread
            df.at[i, "total_line"] = r.total
            n += 1
    df.to_csv(p, index=False)
    sinmapa = sorted(set(cache.home_espn) - set(inv))
    print(f"{s.upper()}: {n} juegos con momio en {p.name}" + (f" (sin equipo: {', '.join(map(str, sinmapa))})" if sinmapa else ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ligas", nargs="+", default=list(LIGAS), choices=list(LIGAS))
    ap.add_argument("--dias", type=int, default=3, help="días hacia atrás para la línea de cierre")
    ap.add_argument("--adelante", type=int, default=7)
    ap.add_argument("--desde")
    ap.add_argument("--hasta")
    ap.add_argument("--hoy")
    a = ap.parse_args()
    hoy = date.fromisoformat(a.hoy) if a.hoy else date.today()
    desde = date.fromisoformat(a.desde) if a.desde else hoy - timedelta(days=a.dias)
    hasta = date.fromisoformat(a.hasta) if a.hasta else hoy + timedelta(days=a.adelante)
    for s in a.ligas:
        try:
            cache = actualizar(s, desde, hasta, hoy)
            cruzar(s, cache)
        except Exception as e:  # noqa: BLE001
            print(f"{s.upper()}: ERROR {e}")


if __name__ == "__main__":
    main()
