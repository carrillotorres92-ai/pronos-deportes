#!/usr/bin/env python3
"""Pronósticos por jugador (props) para NBA, NHL y NFL.

Fuentes (box score por jugador y juego):
  - NBA: hoopR (sportsdataverse) player_box por temporada.
  - NHL: api.nhle.com/stats skater/summary por juego (isGame=true), por rangos de fechas.
  - NFL: nflverse stats_player_week_<año>.csv.
Se guardan en deportes_data/JUG_<LIGA>.csv; `python deportes/jugadores.py --bajar` actualiza (la NBA y la NFL
rebajan la temporada en curso; la NHL solo pide los días nuevos).

Proyección de cada estadística (sin mirar el juego que se pronostica):
  - promedio con peso exponencial (vida media H juegos) del propio jugador, encogido hacia el promedio de la liga;
  - NBA: tasa por minuto × minutos esperados; NHL/NFL: por juego;
  - contexto del juego: (puntos esperados del equipo / su promedio reciente) ** alfa; alfa se ajusta con la prueba.
Distribución: binomial negativa (conteos) o normal (yardas), con la dispersión medida en la prueba histórica
(`python deportes/jugadores.py --probar`, escribe jugadores_params.json).
"""
import argparse
import io
import json
import math
import os
import re
import sys
import time
import unicodedata
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import nbinom, norm, poisson

AQUI = Path(__file__).resolve().parent
DATA = Path(os.environ.get("DEPORTES_DATA_DIR", AQUI.parent / "deportes_data"))
PARAMS = AQUI / "jugadores_params.json"
UA = {"User-Agent": "Mozilla/5.0 (pronosticos-dashboard)"}

# estadísticas por liga: clave -> (columna o suma, etiqueta, unidad, distribución)
STATS = {
    "nba": {"pts": ("pts", "Puntos", "puntos", "nb"), "reb": ("reb", "Rebotes", "rebotes", "nb"),
            "ast": ("ast", "Asistencias", "asistencias", "nb"), "tpm": ("tpm", "Triples", "triples", "nb"),
            "pra": (("pts", "reb", "ast"), "Puntos + rebotes + asistencias", "P+R+A", "nb"),
            "pr": (("pts", "reb"), "Puntos + rebotes", "P+R", "nb"),
            "pa": (("pts", "ast"), "Puntos + asistencias", "P+A", "nb"),
            "ra": (("reb", "ast"), "Rebotes + asistencias", "R+A", "nb"),
            "stl": ("stl", "Robos", "robos", "nb"), "blk": ("blk", "Tapones", "tapones", "nb"),
            "sb": (("stl", "blk"), "Robos + tapones", "robos + tapones", "nb")},
    "nhl": {"g": ("g", "Gol", "goles", "nb"), "a": ("a", "Asistencias", "asistencias", "nb"),
            "p": ("p", "Puntos (gol o asistencia)", "puntos", "nb"), "sog": ("sog", "Tiros a gol", "tiros", "nb"),
            "bks": ("bks", "Tiros bloqueados", "bloqueos", "nb")},
    # golpes (hit) se baja pero no se pronostica: en la prueba salía sobreconfiado (45 % -> 37 %)
    "nfl": {"pyd": ("pyd", "Yardas de pase", "yardas", "nb"), "cmp": ("cmp", "Pases completos", "pases", "nb"),
            "ptd": ("ptd", "Touchdowns de pase", "TD", "nb"), "att": ("att", "Pases intentados", "pases", "nb"),
            "car": ("car", "Acarreos", "acarreos", "nb"), "ryd": ("ryd", "Yardas por tierra", "yardas", "nb"),
            "recyd": ("recyd", "Yardas por recepción", "yardas", "nb"), "rec": ("rec", "Recepciones", "recepciones", "nb"),
            "td": (("rtd", "rectd"), "Anota touchdown", "TD", "nb")},
}
H = {"nba": 8, "nhl": 12, "nfl": 6}          # vida media (juegos) del promedio exponencial
DIAS = {"nba": 3, "nhl": 3, "nfl": 7}         # días hacia adelante con props (hoy, mañana y pasado; NFL toda la semana)
K_PRIOR = {"nba": 60.0, "nhl": 8.0, "nfl": 3.0}   # peso del promedio de la liga (minutos NBA; juegos NHL/NFL)


def get(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return r.read()
        except Exception:  # noqa: BLE001
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))


def norm_nombre(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z ]", "", s.replace("-", " "))
    return " ".join(w for w in s.split() if w not in ("jr", "sr", "ii", "iii", "iv"))


# --------------------------------- descarga --------------------------------- #
def nba_temp(d):
    return d.year + 1 if d.month >= 8 else d.year


def bajar_nba():
    out = DATA / "JUG_NBA.csv"
    cur = nba_temp(date.today())
    old = pd.read_csv(out) if out.exists() else pd.DataFrame()
    completo = len(old) and (old.season == cur - 1).any() and "stl" in old.columns
    frames = [old[old.season < cur]] if completo else []
    temps = [cur] if frames else [cur - 1, cur]
    for y in temps:
        url = ("https://raw.githubusercontent.com/sportsdataverse/hoopR-nba-data/main/"
               f"nba/player_box/parquet/player_box_{y}.parquet")
        d = pd.read_parquet(io.BytesIO(get(url)))
        d = d[d.season_type.isin([2, 3]) & ~d.did_not_play.fillna(False).astype(bool)]
        mins = pd.to_numeric(d.minutes, errors="coerce")
        f = pd.DataFrame({"date": pd.to_datetime(d.game_date).dt.strftime("%Y-%m-%d"), "season": d.season,
                          "stype": np.where(d.season_type == 2, "reg", "post"), "gid": d.game_id,
                          "pid": d.athlete_id, "name": d.athlete_display_name, "pos": d.athlete_position_abbreviation,
                          "team": d.team_abbreviation, "opp": d.opponent_team_abbreviation,
                          "home": d.home_away == "home", "min": mins, "pts": d.points, "reb": d.rebounds,
                          "ast": d.assists, "tpm": d.three_point_field_goals_made, "stl": d.steals, "blk": d.blocks,
                          "starter": d.starter})
        f = f[f["min"].fillna(0) > 0]
        frames.append(f)
        print(f"  NBA {y}: {len(f)} filas de jugador")
    d = pd.concat(frames, ignore_index=True).drop_duplicates(["gid", "pid"])
    d.to_csv(out, index=False)
    return d


def nhl_reporte(rep, d0, hoy, paso=2, cat="skater"):
    """Filas por jugador y juego del reporte `rep` (summary, realtime) de api.nhle.com entre d0 y hoy.
    cat: "skater" (jugadores de campo) o "goalie" (porteros)."""
    base = f"https://api.nhle.com/stats/rest/en/{cat}/{rep}?isAggregate=false&isGame=true&limit=100&start={{st}}" \
           "&sort=%5B%7B%22property%22:%22playerId%22,%22direction%22:%22ASC%22%7D,%7B%22property%22:%22gameId%22," \
           "%22direction%22:%22ASC%22%7D%5D&cayenneExp=gameDate%3E=%22{a}%22%20and%20gameDate%3C=%22{b}%22%20and%20gameTypeId%3E=2"
    rows = []
    while d0 <= hoy:
        d1 = min(d0 + timedelta(days=paso), hoy)
        st = 0
        while True:
            js = json.loads(get(base.format(st=st, a=d0, b=d1)))
            rows += js["data"]
            st += 100
            if st >= js.get("total", 0) or not js["data"]:
                break
        d0 = d1 + timedelta(days=1)
    return rows


def bajar_nhl():
    out = DATA / "JUG_NHL.csv"
    old = pd.read_csv(out) if out.exists() else pd.DataFrame()
    hoy = date.today()
    ini = (pd.Timestamp(old.date.max()) - pd.Timedelta(days=3)).date() if len(old) else date(2024, 10, 1)
    rows = nhl_reporte("summary", ini, hoy)
    # golpes y tiros bloqueados (reporte realtime); la primera vez, toda la historia
    ini_rt = ini if len(old) and "hit" in old.columns else (pd.Timestamp(old.date.min()).date() if len(old) else ini)
    rt = nhl_reporte("realtime", ini_rt, hoy, paso=6)
    rt = pd.DataFrame(rt)
    rt = (rt[["gameId", "playerId", "hits", "blockedShots"]].rename(
        columns={"gameId": "gid", "playerId": "pid", "hits": "hit", "blockedShots": "bks"})
        if len(rt) else pd.DataFrame(columns=["gid", "pid", "hit", "bks"]))
    print(f"  NHL realtime: {len(rt)} filas desde {ini_rt}")
    if rows:
        r = pd.DataFrame(rows)
        f = pd.DataFrame({"date": r.gameDate, "season": (r.gameId // 1000000).astype(int) + 1,
                          "stype": np.where(r.gameId // 10000 % 100 == 3, "post", "reg"), "gid": r.gameId,
                          "pid": r.playerId, "name": r.skaterFullName, "pos": r.positionCode, "team": r.teamAbbrev,
                          "opp": r.opponentTeamAbbrev, "home": r.homeRoad == "H", "min": r.timeOnIcePerGame / 60,
                          "g": r.goals, "a": r.assists, "p": r.points, "sog": r.shots})
        f = f[f.gid // 10000 % 100 <= 3]
        d = pd.concat([old, f], ignore_index=True).drop_duplicates(["gid", "pid"], keep="last")
    else:
        d = old
    if len(rt):
        rt = rt.drop_duplicates(["gid", "pid"], keep="last").set_index(["gid", "pid"])
        d = d.set_index(["gid", "pid"])
        for c in ("hit", "bks"):
            if c not in d.columns:
                d[c] = np.nan
            d[c] = rt[c].reindex(d.index).combine_first(d[c])
        d = d.reset_index()
    d.to_csv(out, index=False)
    print(f"  NHL: {len(rows)} filas nuevas, {len(d)} en total")
    try:
        bajar_nhl_porteros()
    except Exception as ex:  # los porteros son un extra de Tendencias: si fallan, no detienen los props
        print(f"  NHL porteros: sin actualizar ({ex})")
    return d


def bajar_nhl_porteros():
    """Porteros por juego (POR_NHL.csv) para la sección de porteros de Tendencias (11-dic-2026).
    gs = fue titular; sa, sv, ga = tiros recibidos, atajadas y goles en contra; dec = G, P, OT o vacío."""
    out = DATA / "POR_NHL.csv"
    old = pd.read_csv(out) if out.exists() else pd.DataFrame()
    hoy = date.today()
    ini = (pd.Timestamp(old.date.max()) - pd.Timedelta(days=3)).date() if len(old) else date(2025, 10, 1)
    rows = nhl_reporte("summary", ini, hoy, paso=6, cat="goalie")
    if rows:
        r = pd.DataFrame(rows)
        dec = np.select([r.wins > 0, r.losses > 0, r.otLosses > 0], ["G", "P", "OT"], "")
        f = pd.DataFrame({"date": r.gameDate, "season": (r.gameId // 1000000).astype(int) + 1,
                          "stype": np.where(r.gameId // 10000 % 100 == 3, "post", "reg"), "gid": r.gameId,
                          "pid": r.playerId, "name": r.goalieFullName, "team": r.teamAbbrev,
                          "opp": r.opponentTeamAbbrev, "home": r.homeRoad == "H", "gs": r.gamesStarted,
                          "min": (r.timeOnIce / 60).round(1), "sa": r.shotsAgainst, "sv": r.saves,
                          "ga": r.goalsAgainst, "dec": dec})
        f = f[f.gid // 10000 % 100 <= 3]
        d = pd.concat([old, f], ignore_index=True).drop_duplicates(["gid", "pid"], keep="last")
    else:
        d = old
    d.to_csv(out, index=False)
    print(f"  NHL porteros: {len(rows)} filas nuevas, {len(d)} en total")
    return d


def bajar_nfl():
    out = DATA / "JUG_NFL.csv"
    hoy = date.today()
    cur = hoy.year if hoy.month >= 3 else hoy.year - 1
    old = pd.read_csv(out) if out.exists() else pd.DataFrame()
    frames = [old[old.season < cur]] if len(old) and (old.season == cur - 1).any() else []
    temps = [cur] if frames else [cur - 1, cur]
    for y in temps:
        d = pd.read_csv(io.BytesIO(get("https://github.com/nflverse/nflverse-data/releases/download/stats_player/"
                                       f"stats_player_week_{y}.csv")), low_memory=False)
        d = d[d.season_type.isin(["REG", "POST"])]
        f = pd.DataFrame({"season": d.season, "week": d.week, "stype": np.where(d.season_type == "REG", "reg", "post"),
                          "gid": d.game_id, "pid": d.player_id, "name": d.player_display_name, "pos": d.position,
                          "team": d.team, "opp": d.opponent_team, "cmp": d.completions, "att": d.attempts,
                          "pyd": d.passing_yards, "ptd": d.passing_tds, "car": d.carries, "ryd": d.rushing_yards,
                          "rtd": d.rushing_tds, "tgt": d.targets, "rec": d.receptions, "recyd": d.receiving_yards,
                          "rectd": d.receiving_tds})
        f = f[f.pos.isin(["QB", "RB", "FB", "WR", "TE"])]
        frames.append(f.fillna({c: 0 for c in ("cmp", "att", "pyd", "ptd", "car", "ryd", "rtd", "tgt", "rec", "recyd", "rectd")}))
        print(f"  NFL {y}: {len(f)} filas de jugador")
    d = pd.concat(frames, ignore_index=True).drop_duplicates(["gid", "pid"])
    d.to_csv(out, index=False)
    return d


def cargar(s):
    d = pd.read_csv(DATA / f"JUG_{s.upper()}.csv", low_memory=False)
    if s == "nfl":
        d["orden"] = d.season * 100 + d.week + np.where(d.stype == "post", 50, 0)
        d["min"] = 1.0
    else:
        d["orden"] = (pd.to_datetime(d.date) - pd.Timestamp("2000-01-01")).dt.days
    for k, (col, *_r) in STATS[s].items():
        if isinstance(col, tuple):
            d[k] = d[list(col)].sum(axis=1, min_count=len(col))
        elif col not in d.columns:
            d[col] = np.nan
    return d.sort_values(["pid", "orden"], kind="stable").reset_index(drop=True)


# ------------------------------- proyección --------------------------------- #
def tasas(s, d):
    """Agrega por jugador el promedio exponencial ANTERIOR a cada juego (pre_*) y el de todos sus juegos (ult_*)."""
    h = H[s]
    keys = list(STATS[s])
    g = d.groupby("pid", sort=False)
    ew = lambda c: g[c].transform(lambda x: x.ewm(halflife=h).mean())   # noqa: E731
    ewp = lambda c: g[c].transform(lambda x: x.ewm(halflife=h).mean().shift(1))   # noqa: E731
    d["n_prev"] = g.cumcount()
    d["pre_min"] = g["min"].transform(lambda x: x.ewm(halflife=4).mean().shift(1)) if s == "nba" else 1.0
    d["ult_min"] = g["min"].transform(lambda x: x.ewm(halflife=4).mean()) if s == "nba" else 1.0
    if s == "nba":
        d["pre_mt"] = ewp("min")
        d["ult_mt"] = ew("min")
    for k in keys:
        d["pre_" + k] = ewp(k)
        d["ult_" + k] = ew(k)
    return d


def grupo_pos(s, pos):
    """Grupo de posición para el promedio de la liga: NFL QB/RB/WR/TE; NHL D/F; NBA uno solo."""
    pos = str(pos)
    if s == "nfl":
        return "RB" if pos == "FB" else pos
    if s == "nhl":
        return "D" if pos == "D" else "F"
    return "*"


def liga_media(s, d):
    """Promedio de la liga por posición, por minuto (NBA) o por juego, para encoger a los de pocos juegos."""
    gp = d.pos.map(lambda x: grupo_pos(s, x))
    out = {}
    for g_, x in d.groupby(gp):
        if s == "nba":
            out[g_] = {k: float(x[k].sum() / x["min"].sum()) for k in STATS[s]}
        else:   # promedio de los titulares de esa posición (los que juegan de verdad), no de todos
            q = x.groupby("pid")[list(STATS[s])].mean()
            top = q[q.sum(axis=1) >= q.sum(axis=1).quantile(.5)]
            out[g_] = {k: float(top[k].mean()) for k in STATS[s]}
    if s == "nba":
        out["*"] = {k: float(d[k].sum() / d["min"].sum()) for k in STATS[s]}
    return out


def prior(s, L, pos, k):
    g_ = grupo_pos(s, pos)
    return (L.get(g_) or L.get("*") or next(iter(L.values())))[k]


def media_base(s, rate_ew, min_ew, n, minutos, L):
    """Media del jugador sin contexto del juego: tasa encogida × minutos (NBA) o por juego."""
    neff = np.minimum(n, 2 * H[s])
    if s == "nba":
        num = rate_ew * min_ew * neff + L * K_PRIOR[s]
        den = min_ew * neff + K_PRIOR[s]
        return num / den * minutos
    return (rate_ew * neff + L * K_PRIOR[s]) / (neff + K_PRIOR[s])


def pr_mas(dist, mu, linea, par):
    """P(estadística > línea) con línea .5."""
    mu = max(mu, 1e-3)
    if dist == "norm":
        sd = par["a"] + par["b"] * mu
        return float(1 - norm.cdf(linea, mu, max(sd, 1.0)))
    r = par.get("r", 1e6)
    k = math.floor(linea)
    if r > 5e4:
        return float(1 - poisson.cdf(k, mu))
    return float(1 - nbinom.cdf(k, r, r / (r + mu)))


def linea_de(dist, mu, par):
    """Línea .5 más cercana a la mediana."""
    if dist == "norm":
        return math.floor(mu) + 0.5
    r = par.get("r", 1e6)
    med = poisson.median(mu) if r > 5e4 else nbinom.median(r, r / (r + mu))
    p = pr_mas(dist, mu, med - 0.5, par)
    return float(med - 0.5) if p < 0.5 + 1e-9 else float(med + 0.5)


# ------------------------------ prueba histórica ------------------------------ #
def ctx_equipo(s, liga_csv):
    """Puntos esperados de cada equipo por juego según el mercado (o el promedio) y su promedio previo."""
    f = pd.read_csv(DATA / f"{s.upper()}.csv", parse_dates=["date"])
    f = f[f.hp.notna()].sort_values("date")
    rows = []
    for side, o in (("home", "away"), ("away", "home")):
        pts = f.hp if side == "home" else f.ap
        sp = f.spread if side == "home" else -f.spread
        esp = (f.total_line - sp) / 2
        rows.append(pd.DataFrame({"date": f.date.dt.strftime("%Y-%m-%d"), "season": f.season, "team": f[side],
                                  "opp": f[o], "pts": pts, "esp": esp}))
    t = pd.concat(rows).sort_values("date").reset_index(drop=True)
    t["prom"] = t.groupby("team").pts.transform(lambda x: x.ewm(halflife=10).mean().shift(1))
    return t


def probar(ligas):
    from scipy.optimize import minimize_scalar
    res = json.loads(PARAMS.read_text(encoding="utf-8")) if PARAMS.exists() else {}
    for s in ligas:
        d = tasas(s, cargar(s))
        L = liga_media(s, d)
        temp = d.season.max() - (1 if s != "nfl" else 0)   # temporada completa más reciente
        if s == "nfl":
            temp = d.season.max() - 1
        T = d[(d.season == temp) & (d.n_prev >= 3)].copy()
        if s == "nba":
            T = T[T.pre_min >= 15]
        if s != "nfl":
            c = ctx_equipo(s, None)
            T = T.merge(c[["date", "team", "esp", "prom"]], on=["date", "team"], how="left")
            T["ctx"] = (T.esp / T.prom).where(T.esp.notna() & T.prom.notna(), 1.0).clip(0.7, 1.4)
        else:
            T["ctx"] = 1.0
        out = {}
        for k, (col, lab, uni, dist) in STATS[s].items():
            Lk = T.pos.map(lambda x: prior(s, L, x, k))
            if s == "nba":
                rate = T["pre_" + k] / T["pre_mt"]
                base = media_base(s, rate, T.pre_mt, T.n_prev, T.pre_min, Lk)
            else:
                base = media_base(s, T["pre_" + k], 1.0, T.n_prev, 1.0, Lk)
            y = T[k].astype(float)
            sel = (base > (0.05 if s == "nhl" else 0.3)) & y.notna()
            if s == "nfl":   # solo los que hacen esa tarea
                sel &= base > {"pyd": 120, "cmp": 10, "att": 15, "ptd": .6, "ryd": 25, "car": 6, "recyd": 20, "rec": 2,
                                "td": .15}[k]
            b, yy, cx = base[sel], y[sel], T.ctx[sel]
            mae = lambda a: float(np.abs(b * cx ** a - yy).mean())   # noqa: E731
            alfa = 0.0 if s == "nfl" else minimize_scalar(mae, bounds=(0, 1.5), method="bounded").x
            mu = b * cx ** alfa
            naive = T.loc[sel].groupby("pid")[k].transform(lambda x: x.expanding().mean().shift(1)).fillna(mu)
            if dist == "nb":
                v = float(((yy - mu) ** 2).mean())
                m2, m1 = float((mu ** 2).mean()), float(mu.mean())
                r = m2 / (v - m1) if v > m1 else 1e6
                par = dict(r=round(float(np.clip(r, 0.5, 1e6)), 3))
            else:
                e = np.abs(yy - mu)
                A = np.vstack([np.ones(len(mu)), mu]).T
                coef = np.linalg.lstsq(A, e * math.sqrt(math.pi / 2), rcond=None)[0]
                par = dict(a=round(float(max(coef[0], 3.0)), 3), b=round(float(max(coef[1], 0.05)), 4))
            # calibración en la línea .5 cercana a la mediana
            lines = np.array([linea_de(dist, m, par) for m in mu])
            p = np.array([pr_mas(dist, m, l_, par) for m, l_ in zip(mu, lines)])
            hit = (yy.to_numpy() > lines).astype(float)
            bins = pd.cut(p, [0, .3, .4, .5, .6, .7, 1])
            cal = pd.DataFrame({"p": p, "y": hit}).groupby(bins, observed=True).agg(p=("p", "mean"), y=("y", "mean"), n=("y", "size"))
            ll = float(-np.mean(hit * np.log(np.clip(p, 1e-4, 1)) + (1 - hit) * np.log(np.clip(1 - p, 1e-4, 1))))
            # calibración del lado favorito (la opción de 50 % o más), para el tablero
            pf, yf = np.maximum(p, 1 - p), np.where(p >= .5, hit, 1 - hit)
            tb = pd.cut(pf, [.5, .6, .7, .8, .9, 1.0], include_lowest=True)
            cal_f = [dict(tramo=f"{int(round(b.left * 100))}–{int(round(b.right * 100))}%", n=int(len(x)),
                          p=round(float(x.p.mean()), 4), y=round(float(x.y.mean()), 4))
                     for b, x in pd.DataFrame({"p": pf, "y": yf}).groupby(tb, observed=True) if len(x) >= 30]
            out[k] = dict(alfa=round(float(alfa), 3), **par, mae=round(mae(alfa), 3), cal=cal_f,
                          mae_prom_temporada=round(float(np.abs(naive - yy).mean()), 3), n=int(sel.sum()),
                          logloss=round(ll, 4))
            print(f"{s.upper()} {k:5s} n={int(sel.sum()):6d} alfa={alfa:.2f} {par} MAE {mae(alfa):.2f} "
                  f"(promedio simple {np.abs(naive - yy).mean():.2f}) logloss {ll:.4f}")
            print("      calibración: " + "  ".join(f"{r_.p:.2f}->{r_.y:.2f} ({r_.n})" for r_ in cal.itertuples()))
        res[s] = dict(temporada=int(temp), H=H[s], liga=L, stats=out)
    PARAMS.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"→ {PARAMS}")


# ------------------------------- uso diario -------------------------------- #
class Props:
    """Props de los juegos próximos de una liga."""
    TOP = {"nba": 8, "nhl": 7}
    NFL_ROL = {"QB": (1, ("pyd", "cmp", "att", "ptd")), "RB": (2, ("ryd", "car", "rec", "recyd", "td")),
               "WR": (3, ("recyd", "rec", "td")), "TE": (1, ("recyd", "rec", "td"))}

    def __init__(self, s, hoy, bajas=None):
        self.s, self.hoy = s, pd.Timestamp(hoy)
        self.ok = (DATA / f"JUG_{s.upper()}.csv").exists() and PARAMS.exists()
        if not self.ok:
            return
        P = json.loads(PARAMS.read_text(encoding="utf-8")).get(s)
        if not P:
            self.ok = False
            return
        self.P, self.L = P["stats"], P["liga"]
        d = cargar(s)
        if s != "nfl":
            d = d[pd.to_datetime(d.date) < self.hoy]
        self.d = tasas(s, d)
        self.ult = self.d.groupby("pid").tail(1).set_index("pid")
        # partidos recientes de cada equipo (para saber quién juega)
        if s == "nfl":
            eq = self.d.groupby("team").orden.apply(lambda x: sorted(x.unique())[-2:])
        else:
            eq = self.d.groupby("team").date.apply(lambda x: sorted(x.unique())[-3:])
        self.recientes = eq.to_dict()
        self.bajas = {}
        for abr, lst in (bajas or {}).items():
            for o, txt, nm, *_ in lst:
                self.bajas[(abr, norm_nombre(nm))] = (o, txt)
        self.cx = ctx_equipo(s, None) if s != "nfl" else None

    def promedio_equipo(self, team):
        if self.cx is None:
            return None
        x = self.cx[self.cx.team == team]
        return float(x.pts.ewm(halflife=10).mean().iloc[-1]) if len(x) else None

    def jugadores(self, team):
        u = self.ult[self.ult.team == team]
        col = "orden" if self.s == "nfl" else "date"
        u = u[u[col].isin(self.recientes.get(team, []))]
        u = u[u.n_prev >= 2]
        keep = []
        for pid, r in u.iterrows():
            b = self.bajas.get((team, norm_nombre(r["name"])))
            if b and b[0] <= 1:          # fuera o duda seria: no se pronostica
                continue
            keep.append((pid, r, b[1] if b else None))
        return keep

    def medias(self, r, ctx):
        s, out = self.s, {}
        for k, (col, lab, uni, dist) in STATS[s].items():
            par = self.P[k]
            Lk = prior(s, self.L, r["pos"], k)
            if s == "nba":
                rate = r["ult_" + k] / r["ult_mt"]
                b = media_base(s, rate, r["ult_mt"], r.n_prev + 1, r["ult_min"], Lk)
            else:
                b = media_base(s, r["ult_" + k], 1.0, r.n_prev + 1, 1.0, Lk)
            out[k] = float(b * ctx ** par["alfa"])
        return out

    def filas(self, g, H_, A_, mh, ma):
        """(grupo, mercado, code, prob, base) de los dos equipos de un juego."""
        s, rows = self.s, []
        if not self.ok:
            return rows
        for team, nm_eq, m_eq in ((g.home, H_, mh), (g.away, A_, ma)):
            prom = self.promedio_equipo(team)
            ctx = float(np.clip(m_eq / prom, 0.7, 1.4)) if prom else 1.0
            js = []
            for pid, r, duda in self.jugadores(team):
                js.append((pid, r, duda, self.medias(r, ctx)))
            if s == "nba":
                js = sorted(js, key=lambda x: -x[1]["ult_min"])[:self.TOP[s]]
                js = [x for x in js if x[1]["ult_min"] >= 15]
                elig = {pid: list(STATS[s]) for pid, *_ in js}
            elif s == "nhl":
                top = sorted(js, key=lambda x: -x[3]["p"])[:self.TOP[s]]
                elig = {pid: list(STATS[s]) for pid, *_ in top}
                # los dos que más bloquean (casi siempre defensas), aunque no estén entre los de más puntos
                extra = [x for x in sorted(js, key=lambda x: -x[3]["bks"]) if x[0] not in elig][:2]
                for x in extra:
                    elig[x[0]] = ["bks", "sog"]
                js = top + extra
            else:
                elig, sel = {}, []
                for pos, (n, ks) in self.NFL_ROL.items():
                    key = {"QB": "pyd", "RB": "ryd", "WR": "recyd", "TE": "recyd"}[pos]
                    cand = sorted([x for x in js if x[1]["pos"] == pos or (pos == "RB" and x[1]["pos"] == "FB")],
                                  key=lambda x: -x[3][key])[:n]
                    for x in cand:
                        elig[x[0]] = list(ks)
                        sel.append(x)
                js = sel
            hist = self.d.set_index("pid")
            for pid, r, duda, mu in js:
                nombre, eq = r["name"], nm_eq + (f", {duda}" if duda else "")
                hj = hist.loc[[pid]].tail(20)
                for k in elig[pid]:
                    col, lab, uni, dist = STATS[s][k]
                    par = self.P[k]
                    if s == "nhl" and k in ("g", "a", "p") or k == "td":
                        lines = [0.5] + ([1.5] if k == "p" and mu[k] >= 0.9 else [])
                    elif k == "ptd":
                        lines = [1.5]
                    else:
                        lines = [linea_de(dist, mu[k], par)]
                    for L in lines:
                        po = pr_mas(dist, mu[k], L, par)
                        hv = hj[k].dropna() if k in hj else hj.iloc[:0, 0]   # sin dato (stat nueva) no cuenta como «no pasó»
                        base = float((hv > L).mean()) if len(hv) >= 5 else None
                        grupo = f"Jugador · {lab}"
                        cod = f"jp:{s}:{pid}:{k}:{L:g}"
                        proy = f"{mu[k]:.1f}" if dist == "norm" or mu[k] >= 3 else f"{mu[k]:.2f}"
                        if L == 0.5 and k in ("g", "td"):
                            rows.append((grupo, f"{nombre} ({eq}) anota · prom. {proy}", cod + ":O", po, base))
                            rows.append((grupo, f"{nombre} ({eq}) no anota", cod + ":U", 1 - po, None if base is None else 1 - base))
                        else:
                            rows.append((grupo, f"{nombre} ({eq}): más de {L:g} {uni} · proy. {proy}", cod + ":O", po, base))
                            rows.append((grupo, f"{nombre} ({eq}): menos de {L:g} {uni}", cod + ":U", 1 - po, None if base is None else 1 - base))
        return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bajar", action="store_true")
    ap.add_argument("--probar", action="store_true")
    ap.add_argument("--ligas", nargs="+", default=["nba", "nhl", "nfl"])
    a = ap.parse_args()
    if a.bajar:
        for s in a.ligas:
            try:
                {"nba": bajar_nba, "nhl": bajar_nhl, "nfl": bajar_nfl}[s]()
            except Exception as e:  # noqa: BLE001
                print(f"  {s.upper()}: no se pudo bajar ({e})")
    if a.probar:
        probar(a.ligas)
