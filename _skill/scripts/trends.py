#!/usr/bin/env python3
"""Tendencias de NBA, NFL y MLB: resumen de liga por temporada, tabla con récord
pitagórico y "suerte", forma reciente, rachas, récord contra el spread y más/menos (NFL),
back-to-backs (NBA), juegos de una carrera (MLB), y ficha de equipo con H2H.

Ejemplos:
    python scripts/trends.py --sport nba
    python scripts/trends.py --sport nfl --team Chiefs --vs Bills
    python scripts/trends.py --sport mlb --season 2025 --json mlb.json
"""
import argparse
import json

import numpy as np
import pandas as pd

from common import cfg, load, match_team, played, season_label, team_label


def pct(x):
    return "-" if pd.isna(x) else f"{100 * x:.1f}%"


def long_form(df: pd.DataFrame) -> pd.DataFrame:
    """Una fila por equipo y juego, con resultado contra el spread y el total."""
    base = dict(date=df.date, season=df.season, stype=df.stype, tl=df.total_line)
    h = pd.DataFrame({**base, "team": df.home, "opp": df.away, "pf": df.hp, "pa": df.ap, "venue": "L",
                      "line": df.spread, "rest": df.home_rest})
    a = pd.DataFrame({**base, "team": df.away, "opp": df.home, "pf": df.ap, "pa": df.hp, "venue": "V",
                      "line": -df.spread, "rest": df.away_rest})
    t = pd.concat([h, a]).sort_values("date", kind="stable").reset_index(drop=True)
    t["win"] = (t.pf > t.pa).astype(int)
    t["diff"] = t.pf - t.pa
    ats = t["diff"] + t["line"]
    t["ats"] = np.where(t.line.isna(), np.nan, np.sign(ats))           # 1 cubrió, 0 push, -1 no
    tot = t.pf + t.pa - t.tl
    t["ou"] = np.where(t.tl.isna(), np.nan, np.sign(tot))
    return t


def streak(wins) -> str:
    w = list(wins)
    if not w:
        return "-"
    last, n = w[-1], 0
    for x in reversed(w):
        if x != last:
            break
        n += 1
    return f"{'G' if last else 'P'}{n}"


def rec(sub) -> str:
    return f"{int(sub.win.sum())}-{int(len(sub) - sub.win.sum())}" if len(sub) else "-"


def league_summary(sport, df) -> pd.DataFrame:
    rows = []
    for s, d in df.groupby("season"):
        r = {"temporada": season_label(sport, s), "juegos": len(d), "pts/equipo": (d.hp.mean() + d.ap.mean()) / 2,
             "total/juego": (d.hp + d.ap).mean(), "local gana": (d.hp > d.ap).mean(),
             "margen local": (d.hp - d.ap).mean()}
        if sport in ("mlb", "lmp", "lmb"):
            r["juegos 1 carrera"] = ((d.hp - d.ap).abs() == 1).mean()
        if sport == "nhl":
            r["por 1 gol"] = ((d.hp - d.ap).abs() == 1).mean()
        if sport == "nfl":
            r["por ≤3 pts"] = ((d.hp - d.ap).abs() <= 3).mean()
        if d.spread.notna().mean() > .5:
            m = d.hp - d.ap + d.spread
            r["local cubre"] = (m[m != 0] > 0).mean()
            fav_home = d.spread < 0
            fav_win = np.where(fav_home, d.hp > d.ap, d.ap > d.hp)[d.spread != 0]
            r["favorito gana"] = fav_win.mean()
        if d.total_line.notna().mean() > .5:
            o = d.hp + d.ap - d.total_line
            r["más (over)"] = (o[o != 0] > 0).mean()
        rows.append(r)
    return pd.DataFrame(rows).set_index("temporada")


def standings(sport, df, last_n) -> pd.DataFrame:
    c = cfg(sport)
    season = df.season.max()
    t = long_form(df[(df.season == season) & (df.stype == "reg")])
    if t.empty:
        t = long_form(df[df.season == season])
    rows = []
    for team, d in t.groupby("team"):
        n = len(d)
        pf, pa = d.pf.sum(), d.pa.sum()
        pyth = pf ** c["pyth_exp"] / (pf ** c["pyth_exp"] + pa ** c["pyth_exp"])
        last = d.tail(last_n)
        r = {"equipo": team_label(team, sport), "G-P": rec(d), "%": d.win.mean(),
             "anota": pf / n, "recibe": pa / n, "dif/j": (pf - pa) / n,
             "% pitag.": pyth, "suerte": d.win.mean() - pyth,
             "local": rec(d[d.venue == "L"]), "visita": rec(d[d.venue == "V"]),
             f"últ.{last_n}": rec(last), f"dif últ.{last_n}": last["diff"].mean(),
             "racha": streak(d.win)}
        if sport == "nba":
            r["b2b"] = rec(d[d.rest == 1])
        if sport in ("mlb", "lmp", "lmb"):
            r["1 carrera"] = rec(d[d["diff"].abs() == 1])
        if d.ats.notna().any():
            r["ATS"] = f"{int((d.ats == 1).sum())}-{int((d.ats == -1).sum())}-{int((d.ats == 0).sum())}"
            r["O/U"] = f"{int((d.ou == 1).sum())}-{int((d.ou == -1).sum())}"
        rows.append(r)
    out = pd.DataFrame(rows).sort_values(["%", "dif/j"], ascending=False).reset_index(drop=True)
    out.index += 1
    return out, season


def team_report(sport, df, team, vs, n=10) -> str:
    c = cfg(sport)
    t = long_form(df)
    d = t[t.team == team]
    cur = d[d.season == d.season.max()]
    name = team_label(team, sport)
    L = [f"## {name} — temporada {season_label(sport, cur.season.max())}", "",
         f"Récord {rec(cur)} · anota {cur.pf.mean():.1f} · recibe {cur.pa.mean():.1f} · "
         f"diferencial {cur['diff'].mean():+.1f} {c['unit']}/juego · racha {streak(d.win)}"]
    for v, lab in (("L", "Local"), ("V", "Visitante")):
        x = cur[cur.venue == v]
        if len(x):
            L.append(f"- {lab}: {rec(x)}, anota {x.pf.mean():.1f}, recibe {x.pa.mean():.1f}")
    if cur.ats.notna().any():
        L.append(f"- Contra el spread: {int((cur.ats == 1).sum())}-{int((cur.ats == -1).sum())}-"
                 f"{int((cur.ats == 0).sum())} · Más/menos: {int((cur.ou == 1).sum())}-{int((cur.ou == -1).sum())}")
    L += ["", f"Últimos {n} juegos:"]
    for r in d.tail(n).itertuples():
        extra = f"  línea {r.line:+g}" if pd.notna(r.line) else ""
        L.append(f"  {r.date:%Y-%m-%d} {'vs' if r.venue == 'L' else ' @'} {r.opp:<5} "
                 f"{int(r.pf)}-{int(r.pa)} {'G' if r.win else 'P'}{extra}")
    blk = d.tail(20).reset_index(drop=True)
    if len(blk) >= 10:
        b = blk.groupby(blk.index // 5).agg(w=("win", "mean"), df=("diff", "mean"))
        L += ["", "Tendencia en bloques de 5 juegos (antiguo → reciente):",
              "  % victorias: " + " → ".join(f"{v:.0%}" for v in b.w),
              "  diferencial: " + " → ".join(f"{v:+.1f}" for v in b.df)]
    if vs:
        h2h = d[d.opp == vs]
        L += ["", f"Enfrentamientos vs {team_label(vs, sport)} en los datos: {rec(h2h)}"]
        for r in h2h.tail(8).itertuples():
            L.append(f"  {r.date:%Y-%m-%d} {'vs' if r.venue == 'L' else ' @'} {int(r.pf)}-{int(r.pa)}")
        L.append("  (muestra pequeña: contexto, no predictor)")
    return "\n".join(L)


def fmt(df, pcts=(), floats=()):
    d = df.copy()
    for c in pcts:
        if c in d:
            d[c] = d[c].map(pct)
    for c in floats:
        if c in d:
            d[c] = d[c].map(lambda v: "-" if pd.isna(v) else f"{v:+.2f}" if c in ("suerte",) else f"{v:.1f}")
    try:
        return d.to_markdown()
    except ImportError:
        return d.to_string()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sport", required=True, choices=["nba", "nfl", "mlb", "nhl", "lmp", "lmb", "ncaam", "ncaaw"])
    ap.add_argument("--team"); ap.add_argument("--vs")
    ap.add_argument("--season", type=int, help="Temporada para la tabla (def. la más reciente)")
    ap.add_argument("--last", type=int, help="Juegos para la forma reciente (def. NFL 5, NBA/MLB 10)")
    ap.add_argument("--json")
    a = ap.parse_args()
    s = a.sport
    a.last = a.last or (5 if s == "nfl" else 10)
    df = played(load(s))
    teams = sorted(set(df.home) | set(df.away))
    if a.team:
        tm = match_team(a.team, s, teams)
        vs = match_team(a.vs, s, teams) if a.vs else None
        print(team_report(s, df, tm, vs, a.last))
        return
    summ = league_summary(s, df)
    print(f"# {cfg(s)['name']} — tendencias por temporada\n")
    print(fmt(summ, pcts=[c for c in summ.columns if c not in ("juegos", "pts/equipo", "total/juego", "margen local")],
              floats=["pts/equipo", "total/juego", "margen local"]))
    sub = df[df.season <= a.season] if a.season else df
    tab, season = standings(s, sub, a.last)
    print(f"\n# Tabla y forma — temporada {season_label(s, season)}\n")
    print(fmt(tab, pcts=["%", "% pitag."], floats=["anota", "recibe", "dif/j", "suerte", f"dif últ.{a.last}"]))
    lucky = tab.sort_values("suerte")
    print("\nMás victorias de las que su diferencial justifica (posible regresión a la baja): " +
          ", ".join(f"{r.equipo} ({r.suerte:+.2f})" for r in lucky.tail(3)[::-1].itertuples()))
    print("Menos de las que merecen (posible mejora): " +
          ", ".join(f"{r.equipo} ({r.suerte:+.2f})" for r in lucky.head(3).itertuples()))
    col = f"dif últ.{a.last}"
    hot = tab.assign(m=tab[col] - tab["dif/j"]).sort_values("m")
    print("En alza (diferencial reciente vs temporada): " +
          ", ".join(f"{r.equipo} ({r.m:+.1f})" for r in hot.tail(3)[::-1].itertuples()))
    print("En baja: " + ", ".join(f"{r.equipo} ({r.m:+.1f})" for r in hot.head(3).itertuples()))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"temporadas": summ.reset_index().to_dict("records"), "tabla": tab.to_dict("records")},
                      f, ensure_ascii=False, indent=2, default=float)
        print(f"\nJSON guardado en {a.json}")


if __name__ == "__main__":
    main()
