#!/usr/bin/env python3
"""Backtest walk-forward de NBA, NFL y MLB exportado a JSON para el dashboard:
fiabilidad.json (métricas por liga y modelo) y calibracion.json.

Evalúa exactamente lo que se publica (nucleo.pronostico: ensamble + ajuste por motivación +
mercado + coherencia del margen) y la recomendación diaria de deportes_menus.evaluar.
Cada semana reentrena solo con juegos anteriores.

    python deportes/deportes_backtest.py
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

AQUI = Path(__file__).resolve().parent
os.environ.setdefault("DEPORTES_DATA_DIR", str(AQUI.parent / "deportes_data"))
sys.path.insert(0, str(Path.home() / ".claude/skills/deportes-predictor/scripts"))
sys.path.insert(0, str(AQUI))

from backtest import default_start, metrics  # noqa: E402
from common import cfg, load, played  # noqa: E402
from models import Elo, Ratings  # noqa: E402

import deportes_menus as menus  # noqa: E402
import motivacion  # noqa: E402
import nucleo  # noqa: E402

OUT = AQUI / "dashboard_datos"
OUT.mkdir(exist_ok=True)
LIGA = {"nba": "NBA", "nfl": "NFL", "nhl": "NHL", "mlb": "MLB", "lmp": "LMP", "lmb": "LMB", "ncaam": "NCAAM", "ncaaw": "NCAAW"}


def run(s, full, start, refit_days):
    c = cfg(s)
    df = played(full)
    rows, t0 = [], start
    while t0 <= df.date.max():
        t1 = t0 + pd.Timedelta(days=refit_days)
        win = df[(df.date >= t0) & (df.date < t1)]
        if len(win):
            train = df[df.date < t0]
            rm, el = Ratings(s).fit(train, ref_date=t0), Elo(s).fit(train)
            B = menus.Base(train)
            base = (train.hp > train.ap).mean()
            for fecha, gd in win.groupby("date"):
                est = motivacion.estados_actuales(s, full, fecha)
                for g in gd.itertuples():
                    p, mh, ma, o, ops, rec = menus.evaluar(s, g, rm, el, c["w_ratings"], B, est)
                    R = nucleo.pronostico(s, g, rm, el, c["w_ratings"], est)
                    rows.append(dict(date=g.date, y=float(g.hp > g.ap), margin=g.hp - g.ap, total=g.hp + g.ap,
                                     p_r=R["pr"], p_e=R["pe"], p_b=base, p_ens=p, p_mkt=R["pm"],
                                     pm=o.margin, pt=o.total, spread=g.spread, tl=g.total_line,
                                     rec_p=rec["prob"] if rec else np.nan,
                                     rec_y=menus.acierto(rec["code"], g.hp, g.ap) if rec else None))
        t0 = t1
    return pd.DataFrame(rows)


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--ligas", nargs="+", default=list(LIGA), choices=list(LIGA))
    ligas = ap.parse_args().ligas
    fiab, calib = [], []
    for s in ligas:
        c = cfg(s)
        full = load(s)
        start = default_start(played(full))
        print(f"{s}: desde {start:%Y-%m-%d}…", flush=True)
        R = run(s, full, start, c["refit_days"])
        R = R[R.margin != 0].copy()
        base, ens = metrics(R.p_b, R.y), metrics(R.p_ens, R.y)
        rr = R[R.rec_y.notna()]
        row = dict(liga=LIGA[s], desde=str(R.date.min().date()), hasta=str(R.date.max().date()), juegos=len(R),
                   ll_base=base["log_loss"], ll_elo=metrics(R.p_e, R.y)["log_loss"],
                   ll_ratings=metrics(R.p_r, R.y)["log_loss"], ll_modelo=ens["log_loss"],
                   brier_base=base["brier"], brier_modelo=ens["brier"],
                   acierto_modelo=ens["acierto"],
                   err_margen=float(np.abs(R.margin - R.pm).mean()), err_total=float(np.abs(R.total - R.pt).mean()),
                   ll_mercado=None, acierto_mercado=None, acierto_ats=None, acierto_ou=None, juegos_mercado=None,
                   rec_juegos=len(rr), rec_prob_media=float(rr.rec_p.mean()) if len(rr) else None,
                   rec_acierto=float(rr.rec_y.astype(float).mean()) if len(rr) else None)
        mk = R.p_mkt.notna()
        if mk.mean() > 0.5:
            m = metrics(R.p_mkt[mk].astype(float), R.y[mk])
            row.update(ll_mercado=m["log_loss"], acierto_mercado=m["acierto"], juegos_mercado=int(mk.sum()),
                       ll_modelo_mismo=metrics(R.p_ens[mk], R.y[mk])["log_loss"])
        sp = R.spread.notna()
        if sp.mean() > 0.5:
            S = R[sp]
            res = S.margin + S.spread
            ok = res != 0
            row["acierto_ats"] = float(((res > 0) == (S.pm > -S.spread))[ok].mean())
        tl = R.tl.notna()
        if tl.mean() > 0.5:
            S = R[tl]
            res = S.total - S.tl
            ok = res != 0
            row["acierto_ou"] = float(((res > 0) == (S.pt > S.tl))[ok].mean())
        fiab.append(row)
        cut = pd.cut(R.p_ens, [0, .2, .3, .4, .5, .6, .7, .8, 1.0])
        for k, g in R.groupby(cut, observed=True):
            calib.append(dict(liga=LIGA[s], tramo=f"{int(k.left * 100)}–{int(k.right * 100)}%",
                              juegos=len(g), prob_media=float(g.p_ens.mean()), frecuencia_real=float(g.y.mean())))
        print(f"  {len(R)} juegos · log loss {base['log_loss']:.3f} → {ens['log_loss']:.3f} · acierto {ens['acierto']:.1%}"
              f" · recomendación {row['rec_prob_media']:.1%} prevista vs {row['rec_acierto']:.1%} real ({len(rr)})")

    # conserva las ligas que no se recalcularon
    hechas = {LIGA[s] for s in ligas}
    for nombre, lst in (("fiabilidad", fiab), ("calibracion", calib)):
        try:
            prev = json.loads((OUT / f"{nombre}.json").read_text(encoding="utf-8"))
            lst[:0] = [r for r in prev if r["liga"] not in hechas]
        except Exception:  # noqa: BLE001
            pass
    orden = list(LIGA.values())
    fiab.sort(key=lambda r: orden.index(r["liga"]))
    calib.sort(key=lambda r: orden.index(r["liga"]))
    (OUT / "fiabilidad.json").write_text(json.dumps(fiab, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "calibracion.json").write_text(json.dumps(calib, ensure_ascii=False, indent=1), encoding="utf-8")
    print("listo")


if __name__ == "__main__":
    main()
