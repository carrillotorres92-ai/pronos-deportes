#!/usr/bin/env python3
"""Validación walk-forward: cada semana reentrena solo con juegos anteriores y pronostica
los siguientes (sin mirar el futuro). Compara Elo, ratings, ensamble, una línea base y,
cuando hay líneas (NFL), el mercado de cierre.

Ejemplos:
    python scripts/backtest.py --sport nfl
    python scripts/backtest.py --sport nba --from 2025-10-01
    python scripts/backtest.py --sport mlb --w 0.5
"""
import argparse

import numpy as np
import pandas as pd

from common import cfg, load, no_vig, played
from models import Elo, Outcome, Ratings, ensemble


def metrics(p, y):
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    y = np.asarray(y, float)
    return {"log_loss": float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean()),
            "brier": float(((p - y) ** 2).mean()),
            "acierto": float(((p > 0.5) == (y > 0.5)).mean()), "n": len(y)}


def default_start(df: pd.DataFrame) -> pd.Timestamp:
    counts = df.groupby("season").size()
    full = counts[counts >= 0.8 * counts.max()].index
    seasons = list(counts.index)
    s = full[-1] if len(full) else seasons[-1]
    if seasons.index(s) == 0 and len(seasons) > 1:
        s = seasons[1]
    return df.loc[df.season == s, "date"].min()


def run(sport, df, start, refit_days, xi=None):
    rows = []
    test = df[df.date >= start]
    t0 = start
    while t0 <= test.date.max():
        t1 = t0 + pd.Timedelta(days=refit_days)
        win = test[(test.date >= t0) & (test.date < t1)]
        if len(win):
            train = df[df.date < t0]
            rm = Ratings(sport, xi).fit(train, ref_date=t0)
            el = Elo(sport).fit(train)
            base = (train.hp > train.ap).mean()
            for g in win.itertuples():
                mh, ma = rm.means(g.home, g.away, g.neutral, g.home_rest, g.away_rest, g.home_sp, g.away_sp)
                o = Outcome(sport, mh, ma, rm, g.neutral)
                rows.append(dict(date=g.date, home=g.home, away=g.away, y=float(g.hp > g.ap),
                                 margin=g.hp - g.ap, total=g.hp + g.ap,
                                 p_r=o.p_home(), p_e=el.prob(g.home, g.away, g.neutral), p_b=base,
                                 pm=o.margin, pt=o.total, spread=g.spread, tl=g.total_line,
                                 p_mkt=no_vig(g.ml_home, g.ml_away),
                                 p_cover=o.cover(g.spread)[0] if pd.notna(g.spread) else np.nan,
                                 p_over=o.over(g.total_line)[0] if pd.notna(g.total_line) else np.nan))
        t0 = t1
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sport", required=True, choices=["nba", "nfl", "mlb", "nhl", "lmp", "lmb", "ncaam", "ncaaw"])
    ap.add_argument("--from", dest="start", help="Fecha inicial del período de prueba (AAAA-MM-DD)")
    ap.add_argument("--refit-days", type=int)
    ap.add_argument("--w", type=float, help="Peso de ratings en el ensamble")
    ap.add_argument("--xi", type=float, help="Decaimiento temporal por día")
    a = ap.parse_args()
    c = cfg(a.sport)
    w = c["w_ratings"] if a.w is None else a.w
    df = played(load(a.sport))
    start = pd.Timestamp(a.start) if a.start else default_start(df)
    print(f"{c['name']}: evaluando desde {start:%Y-%m-%d}, reentrenando cada "
          f"{a.refit_days or c['refit_days']} días con datos previos…")
    R = run(a.sport, df, start, a.refit_days or c["refit_days"], a.xi)
    R = R[R.margin != 0]  # empates NFL (rarísimos)
    R["p_ens"] = [ensemble(r, e, w) for r, e in zip(R.p_r, R.p_e)]

    T = {"Línea base (% local histórico)": metrics(R.p_b, R.y), "Elo": metrics(R.p_e, R.y),
         "Ratings ataque/defensa": metrics(R.p_r, R.y), f"Ensamble (w={w})": metrics(R.p_ens, R.y)}
    mk = R.p_mkt.notna()
    if mk.mean() > 0.5:
        T["— mismo subconjunto: ensamble"] = metrics(R.p_ens[mk], R.y[mk])
        T["— mismo subconjunto: mercado*"] = metrics(R.p_mkt[mk].astype(float), R.y[mk])
    print(f"\nJuegos evaluados: {len(R)} ({R.date.min():%Y-%m-%d} a {R.date.max():%Y-%m-%d})\n")
    print(pd.DataFrame(T).T.round(4).to_string())
    if mk.mean() > 0.5:
        print("* Probabilidades del moneyline de cierre sin margen: la referencia a batir.")

    print(f"\nError absoluto medio — margen: {np.abs(R.margin - R.pm).mean():.2f} {c['unit']}, "
          f"total: {np.abs(R.total - R.pt).mean():.2f}")
    sp = R.spread.notna()
    if sp.mean() > 0.5:
        S = R[sp]
        print(f"  mercado (spread de cierre) — margen: {np.abs(S.margin + S.spread).mean():.2f}; "
              f"modelo en ese subconjunto: {np.abs(S.margin - S.pm).mean():.2f}")
        res = S.margin + S.spread                      # >0 = local cubrió
        pick_home = S.pm > -S.spread
        ok = res != 0
        hit = ((res > 0) == pick_home)[ok].mean()
        edge = (S.pm + S.spread).abs()
        big = ok & (edge >= 2.5)
        print(f"  Contra el spread (ATS): {hit:.1%} de aciertos en {ok.sum()} juegos; "
              f"con diferencia ≥2.5 pts vs la línea: "
              f"{((res > 0) == pick_home)[big].mean():.1%} en {big.sum()} juegos "
              f"(se necesita 52.4% para ganar dinero)")
    tl = R.tl.notna()
    if tl.mean() > 0.5:
        S = R[tl]
        res = S.total - S.tl
        ok = res != 0
        print(f"  Más/menos: {((res > 0) == (S.pt > S.tl))[ok].mean():.1%} de aciertos en {ok.sum()} juegos")

    grid = np.round(np.arange(0, 1.01, 0.1), 1)
    ll = {g: metrics(g * R.p_r + (1 - g) * R.p_e, R.y)["log_loss"] for g in grid}
    best = min(ll, key=ll.get)
    print(f"\nPeso de ratings óptimo en este período: {best} (log loss {ll[best]:.4f}). "
          "Úsalo con --w solo si es estable entre temporadas.")

    cal = pd.cut(R.p_ens, [0, .3, .4, .5, .6, .7, 1.0])
    print("\nCalibración del ensamble (prob. de victoria local):")
    print(R.groupby(cal, observed=True).agg(n=("y", "size"), prob_media=("p_ens", "mean"),
                                            frecuencia_real=("y", "mean")).round(3).to_string())
    skill = 1 - T[f"Ensamble (w={w})"]["brier"] / T["Línea base (% local histórico)"]["brier"]
    print(f"\nMejora del ensamble sobre la línea base (Brier): {skill:.1%}")


if __name__ == "__main__":
    main()
