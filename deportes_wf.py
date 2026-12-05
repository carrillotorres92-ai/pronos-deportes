#!/usr/bin/env python3
"""Walk-forward de TODAS las opciones que se publican por juego (5-dic-2026).

Para cada liga reentrena cada `refit_days` solo con juegos anteriores y guarda, por cada opción de
deportes_menus.evaluar (equipos, hándicap, totales, margen y los extras de NFL/NHL), la probabilidad
publicada, la frecuencia de la liga (base) y si se cumplió. Sirve para calibrar (calibracion_mercados.py)
y para validar el nivel «Alta confianza» (confianza.py).

Salida: _calib/wf_<liga>.csv.gz (columnas: date, season, id, grupo, code, prob, base, y).

    python deportes_wf.py --ligas nba nhl nfl mlb lmp ncaam ncaaw
"""
import argparse
import os
import sys
import time
from pathlib import Path

import pandas as pd

AQUI = Path(__file__).resolve().parent
os.environ.setdefault("DEPORTES_DATA_DIR", str(AQUI / "_datos"))
os.environ["DEPORTES_SIN_CORRECCION"] = "1"   # se mide la probabilidad sin la corrección que de aquí se aprende
sys.path.insert(0, str(AQUI / "_skill" / "scripts"))
sys.path.insert(0, str(AQUI))

from backtest import default_start  # noqa: E402
from common import cfg, load, played  # noqa: E402
from models import Elo, Ratings  # noqa: E402

import deportes_menus as menus  # noqa: E402
import motivacion  # noqa: E402

SALIDA = AQUI / "_calib"


def run(s, desde_temporadas=2):
    c = cfg(s)
    full = load(s)
    df = played(full)
    start = default_start(df)
    temps = sorted(df.season.unique())
    if desde_temporadas > 1:   # una temporada antes que el backtest normal: más datos para calibrar
        i = temps.index(df.loc[df.date == start, "season"].iloc[0])
        if i >= 1:
            start = df.loc[df.season == temps[i - 1], "date"].min() + pd.Timedelta(days=30)
    ot_ok = pd.to_numeric(df["ot"], errors="coerce").notna().mean() > .9
    rows, t0 = [], start
    t_ini = time.time()
    while t0 <= df.date.max():
        t1 = t0 + pd.Timedelta(days=c["refit_days"])
        win = df[(df.date >= t0) & (df.date < t1)]
        if len(win):
            train = df[df.date < t0]
            rm, el = Ratings(s).fit(train, ref_date=t0), Elo(s).fit(train)
            B = menus.Base(train)
            for fecha, gd in win.groupby("date"):
                est = motivacion.estados_actuales(s, full, fecha)
                for g in gd.itertuples():
                    if g.home not in rm.off or g.away not in rm.off:
                        continue
                    try:
                        p, mh, ma, o, ops, rec = menus.evaluar(s, g, rm, el, c["w_ratings"], B, est)
                    except Exception:  # noqa: BLE001
                        continue
                    ot = None
                    if ot_ok and pd.notna(g.ot):
                        ot = bool(float(g.ot))
                    gid = f"{g.date:%Y%m%d}-{g.away}-{g.home}"
                    for r in ops:
                        y = menus.acierto_todo(r["code"], g.hp, g.ap, ot)
                        if y is None or r["prob"] is None:
                            continue
                        rows.append((g.date, g.season, gid, r["grupo"], r["code"], round(float(r["prob"]), 5),
                                     None if r["base"] is None else round(float(r["base"]), 5), int(y),
                                     int(bool(r.get("recomendada")))))
        t0 = t1
    R = pd.DataFrame(rows, columns=["date", "season", "id", "grupo", "code", "prob", "base", "y", "rec"])
    print(f"{s}: {R.id.nunique()} juegos, {len(R)} opciones, desde {start:%Y-%m-%d} ({time.time() - t_ini:.0f} s)",
          flush=True)
    return R


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ligas", nargs="+", default=["nba", "nhl", "nfl", "mlb", "lmp", "ncaam", "ncaaw"])
    a = ap.parse_args()
    SALIDA.mkdir(exist_ok=True)
    for s in a.ligas:
        R = run(s)
        R.to_csv(SALIDA / f"wf_{s}.csv.gz", index=False)


if __name__ == "__main__":
    main()
