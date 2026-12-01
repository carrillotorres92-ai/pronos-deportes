#!/usr/bin/env python3
"""Pronóstico de juegos de NBA, NFL y MLB con el ensamble Elo + ratings de ataque/defensa.

Ejemplos:
    python scripts/predict.py --sport nba --home Lakers --away Celtics
    python scripts/predict.py --sport nfl --home Chiefs --away Bills --spread -2.5 --total 47.5 --ml -135 +115
    python scripts/predict.py --sport mlb --home Yankees --away "Red Sox" --home-sp "Gerrit Cole" --away-sp "Garrett Crochet"
    python scripts/predict.py --sport nfl --upcoming --days 7      # próximos juegos del calendario
    python scripts/predict.py --sport nba --ratings                # ranking de poder
"""
import argparse
import json
import sys

import numpy as np
import pandas as pd

from common import american_to_decimal, cfg, load, match_team, no_vig, norm_txt, played, team_label, upcoming
from models import CTX_NAMES, Elo, Outcome, Ratings, ensemble


def american(p: float) -> str:
    p = min(max(p, 1e-4), 1 - 1e-4)
    return f"{-100 * p / (1 - p):.0f}" if p >= 0.5 else f"+{100 * (1 - p) / p:.0f}"


def last_game_rest(dfp, team, when):
    prev = dfp[((dfp.home == team) | (dfp.away == team)) & (dfp.date < when)]
    return (when - prev.date.max()).days if len(prev) else np.nan


def predict_one(sport, rm, el, w, home, away, when, neutral=False, home_rest=np.nan, away_rest=np.nan,
                home_sp=None, away_sp=None, spread=None, total=None, ml=None):
    mh, ma = rm.means(home, away, neutral, home_rest, away_rest, home_sp, away_sp)
    o = Outcome(sport, mh, ma, rm, neutral)
    pr, pe = o.p_home(), el.prob(home, away, neutral)
    p = ensemble(pr, pe, w)
    r = dict(sport=sport, home=home, away=away, date=str(pd.Timestamp(when).date()), neutral=bool(neutral),
             exp_home=mh, exp_away=ma, margin=o.margin, total=o.total,
             p_elo=pe, p_ratings=pr, p_home=p, fair_spread=o.fair_spread(), fair_total=o.fair_total(),
             elo=(el.rating(home), el.rating(away)), home_rest=home_rest, away_rest=away_rest,
             home_sp=home_sp, away_sp=away_sp)
    if sport in ("mlb", "lmp", "lmb"):
        r["runline_home_-1.5"] = o.cover(-1.5)[0]
        r["runline_away_+1.5"] = 1 - r["runline_home_-1.5"]
        r["over_lines"] = {L: o.over(L)[0] for L in (7.5, 8.5, 9.5)}
        r["top_scores"] = o.top_scores()
        if sport == "mlb":
            r["sp_effect"] = (rm.pitch.get(home_sp), rm.pitch.get(away_sp))
            r["sp_starts"] = (rm.pitch_n.get(home_sp, 0), rm.pitch_n.get(away_sp, 0))
    if spread is not None and not pd.isna(spread):
        pc, push = o.cover(spread)
        r["spread"] = dict(line=spread, p_home_cover=pc, p_push=push, p_away_cover=1 - pc - push)
    if total is not None and not pd.isna(total):
        po, push = o.over(total)
        r["total_line"] = dict(line=total, p_over=po, p_push=push, p_under=1 - po - push)
    if ml and not any(pd.isna(x) for x in ml):
        pm = no_vig(*ml)
        r["moneyline"] = dict(odds=ml, p_market_home=pm,
                              edge_home=p * american_to_decimal(ml[0]) - 1,
                              edge_away=(1 - p) * american_to_decimal(ml[1]) - 1)
    return r


def render(r) -> str:
    s, c = r["sport"], cfg(r["sport"])
    H, A = team_label(r["home"], s), team_label(r["away"], s)
    u = c["unit"]
    L = [f"### {A} @ {H} — {r['date']}" + (" (campo neutral)" if r["neutral"] else ""), ""]
    L.append(f"**Pronóstico:** {H if r['p_home'] >= .5 else A} gana con "
             f"{max(r['p_home'], 1 - r['p_home']):.1%}. Marcador esperado {H} {r['exp_home']:.1f} – "
             f"{r['exp_away']:.1f} {A} (margen {r['margin']:+.1f}, total {r['total']:.1f} {u}).")
    L += ["", "| | Elo | Ratings | **Final** | Momio justo |", "|---|---|---|---|---|"]
    for name, pe, pr, pf in ((f"Gana {H}", r["p_elo"], r["p_ratings"], r["p_home"]),
                             (f"Gana {A}", 1 - r["p_elo"], 1 - r["p_ratings"], 1 - r["p_home"])):
        L.append(f"| {name} | {pe:.1%} | {pr:.1%} | **{pf:.1%}** | {american(pf)} |")
    fs = r["fair_spread"]
    L.append("")
    L.append((f"Línea justa: {H} {fs:+g} · " if s not in ("mlb", "lmp", "lmb") else "") +
             f"Total justo: {r['fair_total']:g} · Elo {r['elo'][0]:.0f} vs {r['elo'][1]:.0f}")
    ctx = []
    for t, rest in ((H, r["home_rest"]), (A, r["away_rest"])):
        if pd.notna(rest) and rest <= 30:
            tag = " (back-to-back)" if s == "nba" and rest == 1 else \
                  " (viene de bye)" if s == "nfl" and 12 <= rest <= 20 else \
                  " (descanso corto)" if s == "nfl" and rest <= 5 else ""
            ctx.append(f"{t}: {rest:.0f} días de descanso{tag}")
    if ctx:
        L.append("Contexto: " + "; ".join(ctx))
    if s == "mlb":
        for t, sp_, eff, n in ((H, r["home_sp"], r["sp_effect"][0], r["sp_starts"][0]),
                               (A, r["away_sp"], r["sp_effect"][1], r["sp_starts"][1])):
            if not sp_:
                L.append(f"Abridor de {t}: no indicado (se asume promedio)")
            elif eff is None:
                L.append(f"Abridor de {t}: {sp_.title()} — sin historial en los datos (se asume promedio)")
            else:
                L.append(f"Abridor de {t}: {sp_.title()} — {eff:+.2f} carreras permitidas vs promedio "
                         f"({n} aperturas en los datos)")
        L.append(f"Run line: {H} -1.5 {r['runline_home_-1.5']:.1%} · {A} +1.5 {r['runline_away_+1.5']:.1%}")
        L.append("Más de: " + " · ".join(f"{k} {v:.1%}" for k, v in r["over_lines"].items()))
        L.append("Marcadores más probables: " + ", ".join(f"{k} ({v:.1%})" for k, v in r["top_scores"]))
    if any(k in r for k in ("spread", "total_line", "moneyline")):
        L += ["", "| Mercado | Línea | Prob. modelo | Nota |", "|---|---|---|---|"]
        if "spread" in r:
            x = r["spread"]
            L.append(f"| Spread | {H} {x['line']:+g} | cubre {H} {x['p_home_cover']:.1%} · {A} "
                     f"{x['p_away_cover']:.1%}" + (f" · push {x['p_push']:.1%}" if x["p_push"] > 0 else "") +
                     f" | {'difiere del mercado' if max(x['p_home_cover'], x['p_away_cover']) > .55 else ''} |")
        if "total_line" in r:
            x = r["total_line"]
            L.append(f"| Total | {x['line']:g} | más {x['p_over']:.1%} · menos {x['p_under']:.1%} | "
                     f"{'difiere del mercado' if max(x['p_over'], x['p_under']) > .55 else ''} |")
        if "moneyline" in r:
            x = r["moneyline"]
            L.append(f"| Moneyline | {H} {x['odds'][0]:+g} / {A} {x['odds'][1]:+g} | mercado {H} "
                     f"{x['p_market_home']:.1%} vs modelo {r['p_home']:.1%} | ventaja {H} {x['edge_home']:+.1%}, "
                     f"{A} {x['edge_away']:+.1%} |")
        L.append("_Con momio -110 se necesita acertar ~52.4% para no perder. Las líneas de cierre "
                 "incorporan lesiones y noticias que el modelo no ve._")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sport", required=True, choices=["nba", "nfl", "mlb", "nhl", "lmp", "lmb", "ncaam", "ncaaw"])
    ap.add_argument("--home"); ap.add_argument("--away")
    ap.add_argument("--date", help="Fecha del juego (AAAA-MM-DD); por defecto el próximo en calendario u hoy")
    ap.add_argument("--neutral", action="store_true")
    ap.add_argument("--spread", type=float, help="Línea del local (negativa = favorito), p.ej. -3.5")
    ap.add_argument("--total", type=float, help="Línea de más/menos")
    ap.add_argument("--ml", nargs=2, type=float, metavar=("LOCAL", "VISITA"), help="Momios americanos")
    ap.add_argument("--home-sp"); ap.add_argument("--away-sp")
    ap.add_argument("--upcoming", action="store_true"); ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--ratings", action="store_true")
    ap.add_argument("--w", type=float, help="Peso de ratings en el ensamble")
    ap.add_argument("--json")
    a = ap.parse_args()
    s, c = a.sport, cfg(a.sport)
    w = c["w_ratings"] if a.w is None else a.w

    full = load(s)
    dfp = played(full)
    rm, el = Ratings(s).fit(dfp), Elo(s).fit(dfp)
    teams = sorted(set(dfp.home) | set(dfp.away))
    print(f"Modelos {c['name']} entrenados con {len(dfp)} juegos hasta {dfp.date.max():%Y-%m-%d}. "
          f"Localía: {rm.hfa:+.2f} {c['unit']}; σ margen {rm.sigma_m:.1f}"
          + (f"; contexto: " + ", ".join(f"{n} {v:+.2f}" for n, v in zip(CTX_NAMES[s], rm.ctx)) if len(rm.ctx) else "")
          + "\n")

    if a.ratings:
        t = rm.table()
        t["elo"] = t.equipo.map(el.rating).round(0)
        t["nombre"] = t.equipo.map(lambda x: team_label(x, s))
        cur = dfp[dfp.season == dfp.season.max()]
        rec = {}
        for tm in teams:
            g = cur[(cur.home == tm) | (cur.away == tm)]
            wins = ((g.home == tm) & (g.hp > g.ap)).sum() + ((g.away == tm) & (g.ap > g.hp)).sum()
            rec[tm] = f"{wins}-{len(g) - wins}"
        t["récord"] = t.equipo.map(rec)
        print(f"## Ranking de poder (ratings en {c['unit']} por juego vs promedio, ponderado por recencia)\n")
        print(t[["nombre", "récord", "ataque", "defensa", "neto", "elo"]].round(2).to_string())
        if s == "mlb" and rm.pitch:
            ps = pd.Series(rm.pitch)
            ps = ps[[rm.pitch_n.get(k, 0) >= 10 for k in ps.index]].sort_values()
            print("\nMejores abridores (carreras permitidas vs promedio, ≥10 aperturas):")
            print("  " + ", ".join(f"{k.title()} {v:+.2f}" for k, v in ps.head(10).items()))
        print()

    jobs = []
    if a.home and a.away:
        h, aw = match_team(a.home, s, teams), match_team(a.away, s, teams)
        when = pd.Timestamp(a.date) if a.date else None
        sched = full[full.hp.isna() & (full.home == h) & (full.away == aw) &
                     (full.date >= (when or pd.Timestamp.today().normalize()))]
        g = sched.iloc[0] if len(sched) else None
        when = when or (g.date if g is not None else pd.Timestamp.today().normalize())
        pick = lambda cli, col: cli if cli is not None else (g[col] if g is not None else None)
        ml = tuple(a.ml) if a.ml else ((g.ml_home, g.ml_away) if g is not None and pd.notna(g.ml_home) else None)
        jobs.append(dict(home=h, away=aw, when=when, neutral=a.neutral or (bool(g.neutral) if g is not None else False),
                         home_sp=norm_txt(a.home_sp) if a.home_sp else pick(None, "home_sp"),
                         away_sp=norm_txt(a.away_sp) if a.away_sp else pick(None, "away_sp"),
                         spread=pick(a.spread, "spread"), total=pick(a.total, "total_line"), ml=ml,
                         rest=(g.home_rest, g.away_rest) if g is not None and when == g.date else None))
    if a.upcoming:
        up = upcoming(full, a.days, a.date)
        if up.empty:
            print(f"No hay juegos programados en los próximos {a.days} días en los datos. "
                  f"Actualiza con fetch_data.py o revisa si es temporada baja.")
        for g in up.itertuples():
            if g.home not in teams or g.away not in teams:
                continue
            jobs.append(dict(home=g.home, away=g.away, when=g.date, neutral=bool(g.neutral),
                             home_sp=g.home_sp, away_sp=g.away_sp, spread=g.spread, total=g.total_line,
                             ml=(g.ml_home, g.ml_away) if pd.notna(g.ml_home) else None,
                             rest=(g.home_rest, g.away_rest)))
    if not jobs and not a.ratings:
        sys.exit("Indica --home y --away, --upcoming o --ratings")

    out = []
    for j in jobs:
        if j.get("rest") is not None:      # descanso según el calendario completo
            hr, ar = j["rest"]
        else:
            hr, ar = last_game_rest(dfp, j["home"], j["when"]), last_game_rest(dfp, j["away"], j["when"])
        r = predict_one(s, rm, el, w, j["home"], j["away"], j["when"], j["neutral"], hr, ar,
                        j["home_sp"], j["away_sp"], j["spread"], j["total"], j["ml"])
        out.append(r)
        print(render(r) + "\n")
    if a.json and out:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2, default=lambda x: float(x) if hasattr(x, "item") else str(x))
        print(f"JSON guardado en {a.json}")


if __name__ == "__main__":
    main()
