#!/usr/bin/env python3
"""Exporta al dashboard "Pronósticos NBA · NFL · MLB" los pronósticos de la skill
deportes-predictor: juegos próximos con escenarios, distribución del margen, líneas de
total, ranking de poder y simulación Monte Carlo del resto de la temporada y los playoffs.

    python deportes/deportes_export.py [--dias 7] [--sims 20000] [--hoy 2026-11-06]
Salida: deportes/dashboard_datos/*.json
"""
import argparse
import json
import math
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

AQUI = Path(__file__).resolve().parent
os.environ.setdefault("DEPORTES_DATA_DIR", str(AQUI.parent / "deportes_data"))
sys.path.insert(0, str(Path.home() / ".claude/skills/deportes-predictor/scripts"))

from common import cfg, load, no_vig, played, season_label, team_label  # noqa: E402
from models import Elo, Outcome, Ratings, ensemble  # noqa: E402
from trends import league_summary, standings  # noqa: E402
from scipy.special import expit  # noqa: E402

import motivacion  # noqa: E402
import nucleo  # noqa: E402

OUT = AQUI / "dashboard_datos"
OUT.mkdir(exist_ok=True)
LIGA = {"nba": "NBA", "nfl": "NFL", "nhl": "NHL", "mlb": "MLB", "lmp": "LMP", "lmb": "LMB", "ncaam": "NCAAM", "ncaaw": "NCAAW"}
DEPORTES = ("nba", "nfl", "nhl", "mlb", "lmp", "lmb", "ncaam", "ncaaw")
GOLES = ("mlb", "nhl", "lmp", "lmb")   # marcador con binomial negativa (pocos tantos)
NCAA = ("ncaam", "ncaaw")
BASQUET = ("nba", "ncaam", "ncaaw")
DIAS_NCAA = 3   # cientos de juegos por semana: solo los próximos días para que los archivos no pesen de más

# ----------------------------- estructura de ligas ----------------------------- #
NBA_ESTE = ["ATL", "BOS", "BKN", "CHA", "CHI", "CLE", "DET", "IND", "MIA", "MIL", "NY", "ORL", "PHI", "TOR", "WSH"]
NFL_DIV = {
    "AFC Este": ["BUF", "MIA", "NE", "NYJ"], "AFC Norte": ["BAL", "CIN", "CLE", "PIT"],
    "AFC Sur": ["HOU", "IND", "JAX", "TEN"], "AFC Oeste": ["DEN", "KC", "LV", "LAC"],
    "NFC Este": ["DAL", "NYG", "PHI", "WAS"], "NFC Norte": ["CHI", "DET", "GB", "MIN"],
    "NFC Sur": ["ATL", "CAR", "NO", "TB"], "NFC Oeste": ["ARI", "LA", "SF", "SEA"],
}
NHL_DIV = {
    "Este Atlántico": ["BOS", "BUF", "DET", "FLA", "MTL", "OTT", "TBL", "TOR"],
    "Este Metropolitana": ["CAR", "CBJ", "NJD", "NYI", "NYR", "PHI", "PIT", "WSH"],
    "Oeste Central": ["CHI", "COL", "DAL", "MIN", "NSH", "STL", "UTA", "WPG"],
    "Oeste Pacífico": ["ANA", "CGY", "EDM", "LAK", "SEA", "SJS", "VAN", "VGK"],
}
MLB_DIV = {
    "AL Este": ["BAL", "BOS", "NYY", "TB", "TOR"], "AL Central": ["CWS", "CLE", "DET", "KC", "MIN"],
    "AL Oeste": ["ATH", "HOU", "LAA", "SEA", "TEX"], "NL Este": ["ATL", "MIA", "NYM", "PHI", "WSH"],
    "NL Central": ["CHC", "CIN", "MIL", "PIT", "STL"], "NL Oeste": ["AZ", "COL", "LAD", "SD", "SF"],
}


_CONF_NCAA = {}


def conf_ncaa(s):
    if s not in _CONF_NCAA:
        e = pd.read_csv(Path(os.environ["DEPORTES_DATA_DIR"]) / f"{s.upper()}_equipos.csv", dtype=str)
        _CONF_NCAA[s] = dict(zip(e.abr, e.conferencia))
    return _CONF_NCAA[s]


def conf_div(s, t):
    if s == "lmp":   # una sola tabla de 10 equipos
        return "LMP", None
    if s == "lmb":   # zonas Norte y Sur
        from teams import LMB_ZONA
        for z, ts in LMB_ZONA.items():
            if t in ts:
                return "LMB", f"Zona {z}"
        return "LMB", None
    if s in NCAA:
        return conf_ncaa(s).get(t), None
    if s == "nba":
        return ("Este" if t in NBA_ESTE else "Oeste"), None
    table = NFL_DIV if s == "nfl" else NHL_DIV if s == "nhl" else MLB_DIV
    for d, ts in table.items():
        if t in ts:
            return d.split()[0], d
    return None, None


def american(p):  # 13-dic-2026 (pedido del usuario): el momio justo ahora va en decimal (1 / p); conserva el nombre
    p = min(max(p, 1e-4), 1 - 1e-4)
    return f"{1 / p:.2f}"


def f(x, nd=4):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), nd)


# ------------------------------ un juego ------------------------------------ #
UMBRAL = {"nba": 10, "nfl": 7, "ncaam": 10, "ncaaw": 10}
RANGOS = {"nba": [(15, 999), (6, 14), (1, 5)], "nfl": [(15, 999), (8, 14), (1, 7)]}
RANGOS["ncaam"] = RANGOS["ncaaw"] = RANGOS["nba"]
RANGOS["nhl"] = RANGOS["mlb"] = RANGOS["lmp"] = RANGOS["lmb"] = [(3, 999), (2, 2), (1, 1)]
UMBRAL["nhl"] = UMBRAL["mlb"] = UMBRAL["lmp"] = UMBRAL["lmb"] = 1


def margin_pmf(mu, sd, lo=-90, hi=90):
    m = np.arange(lo, hi + 1)
    p = norm.cdf(m + .5, mu, sd) - norm.cdf(m - .5, mu, sd)
    return m, p


ESTADO_TXT = {"eliminado": "ya sin opción de playoffs", "fijo": "ya tiene su lugar decidido en la tabla",
              "1.º seguro": "ya aseguró el 1.er lugar de su conferencia"}


def game(s, rm, el, w, g, liga, est=None):
    # medias, ajuste por lo que se juega cada equipo, ensamble, mercado y coherencia (nucleo.py)
    R = nucleo.pronostico(s, g, rm, el, w, est)
    p, pe, pr, mh, ma, o = R["p"], R["pe"], R["pr"], R["mh"], R["ma"], R["o"]
    adj, eh, ea = R["adj"], R["eh"], R["ea"]
    H, A = team_label(g.home, s), team_label(g.away, s)
    gid = f"{liga.lower()}-{g.date:%Y%m%d}-{g.away}-{g.home}".lower()
    sd_team = math.sqrt(rm.sigma_m ** 2 + rm.sigma_t ** 2) / 2
    ctx = []
    for t, r in ((H, g.home_rest), (A, g.away_rest)):
        if pd.notna(r) and r <= 30:
            tag = " (back-to-back)" if s in BASQUET + ("nhl",) and r == 1 else \
                " (viene de semana libre)" if s == "nfl" and 12 <= r <= 20 else \
                " (descanso corto)" if s == "nfl" and r <= 5 else ""
            ctx.append(f"{t}: {r:.0f} días de descanso{tag}")
    ef = motivacion.efectos(s)
    for t, e_ in ((H, eh), (A, ea)):
        if e_:
            ctx.append(f"{t}: {ESTADO_TXT[e_]} (el modelo le resta {abs(ef[e_]):.1f} {cfg(s)['unit']})")
    row = dict(id=gid, liga=liga, fecha=f"{g.date:%Y-%m-%d}", local=H, visitante=A, local_abr=g.home,
               visita_abr=g.away, p_local=f(p), p_visita=f(1 - p), p_elo_local=f(pe), p_ratings_local=f(pr),
               pts_local=f(mh, 1), pts_visita=f(ma, 1), margen=f(o.margin, 1), total=f(o.total, 1),
               pts_local_p10=f(mh - 1.2816 * sd_team, 0), pts_local_p90=f(mh + 1.2816 * sd_team, 0),
               pts_visita_p10=f(ma - 1.2816 * sd_team, 0), pts_visita_p90=f(ma + 1.2816 * sd_team, 0),
               linea_justa=o.fair_spread(), total_justo=o.fair_total(),
               momio_justo_local=american(p), momio_justo_visita=american(1 - p),
               elo_local=f(el.rating(g.home), 0), elo_visita=f(el.rating(g.away), 0),
               descanso_local=f(g.home_rest, 0), descanso_visita=f(g.away_rest, 0),
               contexto="; ".join(ctx) or None, motivacion_local=eh, motivacion_visita=ea,
               ajuste_motivacion=f(adj, 1) if adj else None, favorito=H if p >= .5 else A, p_favorito=f(max(p, 1 - p)),
               spread=f(g.spread, 1), total_mercado=f(g.total_line, 1), ml_local=f(g.ml_home, 0),
               ml_visita=f(g.ml_away, 0), p_mercado_local=None, p_cubre_local=None, p_cubre_visita=None,
               p_mas_mercado=None, p_menos_mercado=None, dif_mercado=None)
    pm = no_vig(g.ml_home, g.ml_away) if pd.notna(g.ml_home) else None
    if pm is not None:
        row["p_mercado_local"] = f(pm)
        row["dif_mercado"] = f(p - pm)
    if pd.notna(g.spread):
        pc, push = o.cover(g.spread)
        row.update(p_cubre_local=f(pc), p_cubre_visita=f(1 - pc - push))
    if pd.notna(g.total_line):
        po, push = o.over(g.total_line)
        row.update(p_mas_mercado=f(po), p_menos_mercado=f(1 - po - push))

    # distribución del margen (normal discretizada del modelo de ratings), escalada a la
    # probabilidad final de victoria de cada lado: el empate en 90 min se va a prórroga
    if s in GOLES:   # margen exacto de la distribución conjunta de goles/carreras
        i_, j_ = np.indices(o.joint.shape)
        m = np.arange(-30, 31)
        pmf = np.array([o.joint[(i_ - j_) == k].sum() for k in m])
        # empate en el tiempo regular: se decide en prórroga/penales/extra innings por 1
        eq = pmf[m == 0].sum()
        pmf = pmf.copy(); pmf[m == 0] = 0
        pmf[m == 1] += eq * p; pmf[m == -1] += eq * (1 - p)
    else:
        m, pmf = margin_pmf(o.margin, rm.sigma_m)
    pos, neg = pmf * (m > 0), pmf * (m < 0)
    pos, neg = pos / pos.sum() * p, neg / neg.sum() * (1 - p)
    filas_m = []
    orden = 0
    for (a, b) in RANGOS[s]:                              # visita, de mayor a menor margen
        orden += 1
        filas_m.append(dict(id=gid, orden=orden, lado="visita", rango=f"{A} por {a}+" if b > 900 else f"{A} por {a}" if a == b else f"{A} por {a}–{b}",
                            prob=f(neg[(m <= -a) & (m >= -b)].sum())))
    for (a, b) in reversed(RANGOS[s]):
        orden += 1
        filas_m.append(dict(id=gid, orden=orden, lado="local", rango=f"{H} por {a}+" if b > 900 else f"{H} por {a}" if a == b else f"{H} por {a}–{b}",
                            prob=f(pos[(m >= a) & (m <= b)].sum())))

    # tres escenarios: favorito holgado, favorito apretado, sorpresa
    K = UMBRAL[s]
    fav_local = p >= .5
    fav, dog = (H, A) if fav_local else (A, H)
    # mf: margen a favor del favorito; mdog: a favor del no favorito (mismo índice que m)
    dist_fav, mf = (pos, m) if fav_local else (neg, -m)
    dd, mdog = (neg, -m) if fav_local else (pos, m)
    big = dist_fav * (mf > K)
    small = dist_fav * ((mf > 0) & (mf <= K))

    def marcador(margin_fav):
        t = o.total
        fav_pts, dog_pts = (t + margin_fav) / 2, (t - margin_fav) / 2
        hp_, ap_ = (fav_pts, dog_pts) if fav_local else (dog_pts, fav_pts)
        return f"{round(hp_)}-{round(ap_)}"

    esc = []
    for lab, dist, mm, sign in ((f"Gana {dog} (no favorito)", dd, mdog, -1),
                                (f"Gana {fav} por {K}" if K == 1 else f"Gana {fav} por {K} o menos", small, mf, 1),
                                (f"Gana {fav} por más de {K}", big, mf, 1)):
        pp = dist.sum()
        cm = (dist * mm).sum() / pp if pp > 0 else 0
        esc.append((lab, pp, sign * cm))
    esc.sort(key=lambda x: x[1])
    for k, (lab, pp, cm) in enumerate(esc, 1):
        row[f"esc{k}_resultado"] = lab
        row[f"esc{k}_prob"] = f(pp)
        row[f"esc{k}_marcador"] = marcador(cm)
        row[f"esc{k}_margen"] = f(abs(cm), 1)
    row["p_holgado"] = f(big.sum())
    row["p_cerrado"] = f(small.sum() + dd[mdog <= K].sum())   # se decide por K o menos, gane quien gane

    # líneas de total
    step = 5 if s in BASQUET else 1 if s in GOLES else 3.5
    lines = sorted({o.fair_total() + k * step for k in (-2, -1, 0, 1, 2)} |
                   ({float(g.total_line)} if pd.notna(g.total_line) else set()))
    filas_t = []
    for L in lines:
        L = math.floor(L) + .5 if L == int(L) and not (pd.notna(g.total_line) and L == g.total_line) else L
        po, push = o.over(L)
        filas_t.append(dict(id=gid, linea=L, p_mas=f(po), p_menos=f(1 - po - push),
                            mercado=bool(pd.notna(g.total_line) and L == g.total_line)))
    filas_t = list({r["linea"]: r for r in filas_t}.values())
    return row, filas_m, filas_t


# ------------------------------ simulación ------------------------------------ #
def series_prob(ph_hi, ph_lo):
    """P(gana el de mejor siembra) a 4 de 7 con formato 2-2-1-1-1.
    ph_hi: P(gana el mejor) cuando es local; ph_lo: P(gana el mejor) de visita."""
    home = [1, 1, 0, 0, 1, 0, 1]
    memo = {}

    def rec(i, a, b):
        if a == 4:
            return 1.0
        if b == 4:
            return 0.0
        k = (i, a, b)
        if k not in memo:
            q = ph_hi if home[i] else ph_lo
            memo[k] = q * rec(i + 1, a + 1, b) + (1 - q) * rec(i + 1, a, b + 1)
        return memo[k]
    return rec(0, 0, 0)


def simulate(s, rm, el, w, full, dfp, hoy, N, rng):
    season = dfp.season.max()
    cur = dfp[(dfp.season == season) & (dfp.stype == "reg")]
    rest = full[full.hp.isna() & (full.season == season) & (full.date >= hoy) & (full.stype == "reg")]
    teams = sorted(set(dfp[dfp.season == season].home) | set(dfp[dfp.season == season].away))
    ti = {t: i for i, t in enumerate(teams)}
    T = len(teams)
    wins0 = np.zeros(T)
    gp0 = np.zeros(T)
    for g in cur.itertuples():
        wins0[ti[g.home]] += g.hp > g.ap
        wins0[ti[g.away]] += g.ap > g.hp
        if g.hp == g.ap:
            wins0[ti[g.home]] += .5; wins0[ti[g.away]] += .5
        gp0[ti[g.home]] += 1; gp0[ti[g.away]] += 1
    ps = []
    for g in rest.itertuples():
        # misma probabilidad que la publicada (incluye el mercado cuando ya hay línea)
        ps.append(nucleo.pronostico(s, g, rm, el, w, coherente=False)["p"])
    ps = np.array(ps)
    hi = rest.home.map(ti).to_numpy()
    ai = rest.away.map(ti).to_numpy()
    W = np.tile(wins0, (N, 1))
    if len(ps):
        res = rng.random((N, len(ps))) < ps
        Hm = np.zeros((len(ps), T)); Hm[np.arange(len(ps)), hi] = 1
        Am = np.zeros((len(ps), T)); Am[np.arange(len(ps)), ai] = 1
        W += res @ Hm + (~res) @ Am
    games_total = gp0 + np.bincount(hi, minlength=T) + np.bincount(ai, minlength=T)

    # probabilidades por pareja (local, visita) y en campo neutral
    P = np.full((T, T), .5)
    Pn = np.full((T, T), .5)
    for i, a in enumerate(teams):
        for j, b in enumerate(teams):
            if i != j:
                mh, ma = rm.means(a, b, False)
                P[i, j] = ensemble(Outcome(s, mh, ma, rm, False).p_home(), el.prob(a, b, False), w)
                mh, ma = rm.means(a, b, True)
                Pn[i, j] = ensemble(Outcome(s, mh, ma, rm, True).p_home(), el.prob(a, b, True), w)

    key = W + rng.random(W.shape) * 0.01                   # desempate aleatorio
    stats = {t: dict(playoffs=0, playin=0, division=0, bye=0, final_conf=0, final=0, campeon=0, seed1=0)
             for t in teams}
    cnt = {k: np.zeros((N, T), bool) for k in ("playoffs", "playin", "division", "bye", "final_conf", "final", "campeon")}
    conf_of = np.array([conf_div(s, t)[0] for t in teams])
    confs = sorted(set(conf_of))
    champs_conf = {}
    if s == "nba":
        S = np.zeros((T, T))
        for i in range(T):
            for j in range(T):
                if i != j:
                    S[i, j] = series_prob(P[i, j], 1 - P[j, i])
        n_idx = np.arange(N)
        for c in confs:
            idx = np.where(conf_of == c)[0]
            order = idx[np.argsort(-key[:, idx], axis=1)]       # (N, 15) de mejor a peor
            for k in range(6):
                cnt["playoffs"][n_idx, order[:, k]] = True
            for k in range(6, 10):
                cnt["playin"][n_idx, order[:, k]] = True
            s7, s8, s9, s10 = order[:, 6], order[:, 7], order[:, 8], order[:, 9]
            g1 = np.where(rng.random(N) < P[s7, s8], s7, s8)
            l1 = np.where(g1 == s7, s8, s7)
            g2 = np.where(rng.random(N) < P[s9, s10], s9, s10)
            g3 = np.where(rng.random(N) < P[l1, g2], l1, g2)
            seeds = np.column_stack([order[:, :6], g1, g3])        # siembras 1..8
            cnt["playoffs"][n_idx, g1] = True
            cnt["playoffs"][n_idx, g3] = True

            def series(a, b):  # a, b columnas de siembra (índices de equipo); mejor = menor siembra
                win = rng.random(N) < S[a, b]
                return np.where(win, a, b)
            r1 = [series(seeds[:, 0], seeds[:, 7]), series(seeds[:, 3], seeds[:, 4]),
                  series(seeds[:, 1], seeds[:, 6]), series(seeds[:, 2], seeds[:, 5])]
            seed_no = np.zeros((N, T), int)
            for k in range(8):
                seed_no[n_idx, seeds[:, k]] = k + 1

            def better(a, b):
                sa, sb = seed_no[n_idx, a], seed_no[n_idx, b]
                return np.where(sa < sb, a, b), np.where(sa < sb, b, a)
            r2 = []
            for a, b in ((r1[0], r1[1]), (r1[2], r1[3])):
                x, y = better(a, b)
                r2.append(series(x, y))
            x, y = better(r2[0], r2[1])
            cc = series(x, y)
            cnt["final_conf"][n_idx, r2[0]] = True
            cnt["final_conf"][n_idx, r2[1]] = True
            cnt["final"][n_idx, cc] = True
            champs_conf[c] = cc
        a, b = champs_conf[confs[0]], champs_conf[confs[1]]
        a_best = key[n_idx, a] >= key[n_idx, b]
        x, y = np.where(a_best, a, b), np.where(a_best, b, a)
        champ = np.where(rng.random(N) < S[x, y], x, y)
        cnt["campeon"][n_idx, champ] = True
    elif s == "nfl":
        n_idx = np.arange(N)
        divs = {d: [ti[t] for t in ts] for d, ts in NFL_DIV.items()}
        for c in confs:
            winners = []
            for d, ids in divs.items():
                if not d.startswith(c):
                    continue
                ids = np.array(ids)
                wv = ids[np.argmax(key[:, ids], axis=1)]
                cnt["division"][n_idx, wv] = True
                winners.append(wv)
            winners = np.column_stack(winners)                       # (N, 4)
            wk = key[n_idx[:, None], winners]
            winners = winners[n_idx[:, None], np.argsort(-wk, axis=1)]
            idx = np.where(conf_of == c)[0]
            kk = key[:, idx].copy()
            for j in range(4):
                kk[idx[None, :] == winners[:, j:j + 1]] = -1e9
            wc = idx[np.argsort(-kk, axis=1)[:, :3]]
            seeds = np.column_stack([winners, wc])                   # siembras 1..7
            for k in range(7):
                cnt["playoffs"][n_idx, seeds[:, k]] = True
            cnt["bye"][n_idx, seeds[:, 0]] = True

            def game1(a, b, M=P):  # a local
                return np.where(rng.random(N) < M[a, b], a, b)
            w1 = [game1(seeds[:, 1], seeds[:, 6]), game1(seeds[:, 2], seeds[:, 5]), game1(seeds[:, 3], seeds[:, 4])]
            seed_no = np.zeros((N, T), int)
            for k in range(7):
                seed_no[n_idx, seeds[:, k]] = k + 1
            surv = np.column_stack(w1)
            ss = seed_no[n_idx[:, None], surv]
            surv = surv[n_idx[:, None], np.argsort(ss, axis=1)]      # de mejor a peor
            d1 = game1(seeds[:, 0], surv[:, 2])
            d2 = game1(surv[:, 0], surv[:, 1])
            cnt["final_conf"][n_idx, d1] = True
            cnt["final_conf"][n_idx, d2] = True
            better = seed_no[n_idx, d1] < seed_no[n_idx, d2]
            cc = np.where(better, game1(d1, d2), game1(d2, d1))
            cnt["final"][n_idx, cc] = True
            champs_conf[c] = cc
        a, b = champs_conf[confs[0]], champs_conf[confs[1]]
        champ = np.where(rng.random(N) < Pn[a, b], a, b)
        cnt["campeon"][n_idx, champ] = True

    proj, dist = [], []
    for t, i in ti.items():
        wv = W[:, i]
        r = dict(liga=LIGA[s], equipo=t, victorias_actuales=f(wins0[i], 1), juegos_jugados=int(gp0[i]),
                 juegos_totales=int(games_total[i]), victorias_proy=f(wv.mean(), 1),
                 derrotas_proy=f(games_total[i] - wv.mean(), 1),
                 victorias_p10=f(np.percentile(wv, 10), 0), victorias_p90=f(np.percentile(wv, 90), 0))
        for k in cnt:
            r["p_" + k] = f(cnt[k][:, i].mean())
        if s == "nba":
            r["p_division"] = None; r["p_bye"] = None
        else:
            r["p_playin"] = None
        proj.append(r)
        vals, c_ = np.unique(wv, return_counts=True)
        for v, c2 in zip(vals, c_):
            if c2 / N >= 0.002:
                dist.append(dict(liga=LIGA[s], equipo=t, victorias=f(v, 1), prob=f(c2 / N)))
    return proj, dist, len(ps), season


# ------------------------------------ main ------------------------------------- #
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias", type=int, default=7)
    ap.add_argument("--sims", type=int, default=20000)
    ap.add_argument("--hoy")
    a = ap.parse_args()
    hoy = pd.Timestamp(a.hoy) if a.hoy else pd.Timestamp.today().normalize()
    rng = np.random.default_rng(20261106)
    juegos, margenes, totales, ranking, victorias, temporadas, ligas, abridores = [], [], [], [], [], [], [], []
    for s in DEPORTES:
        c = cfg(s)
        w = c["w_ratings"]
        full = load(s)
        dfp = played(full)
        rm, el = Ratings(s).fit(dfp), Elo(s).fit(dfp)
        liga = LIGA[s]
        dias = min(a.dias, DIAS_NCAA) if s in NCAA else a.dias
        up = full[full.hp.isna() & (full.date >= hoy) & (full.date < hoy + pd.Timedelta(days=dias))]
        up = up.drop_duplicates(subset=["date", "home", "away"])   # doble juego: un solo pronóstico
        est = motivacion.estados_actuales(s, full, hoy)
        if est:
            print(f"{liga}: ya sin nada en juego -> " + ", ".join(f"{k} ({v})" for k, v in sorted(est.items())))
        n_up = 0
        for g in up.itertuples():
            if g.home not in rm.off or g.away not in rm.off:
                continue
            r, fm, ft = game(s, rm, el, w, g, liga, est)
            juegos.append(r); margenes += fm; totales += ft
            n_up += 1
        # tabla y ranking
        tab, season = standings(s, dfp, 5 if s == "nfl" else 10)
        tab_by = {row["equipo"]: row for row in tab.to_dict("records")}
        rt = rm.table()
        if s in ("lmp", "lmb"):   # franquicias que ya no juegan (Sultanes, Tucson) se quedan solo en el modelo
            actuales = set(full[full.season == season].home) | set(full[full.season == season].away)
            rt = rt[rt.equipo.isin(actuales)].reset_index(drop=True)
        proj_by, n_rest = {}, 0
        if s in ("nba", "nfl"):
            proj, dist, n_rest, _ = simulate(s, rm, el, w, full, dfp, hoy, a.sims, rng)
            proj_by = {p["equipo"]: p for p in proj}
            victorias += dist
        for k, rr in enumerate(rt.itertuples(), 1):
            name = team_label(rr.equipo, s)
            st = tab_by.get(name, {})
            cf, dv = conf_div(s, rr.equipo)
            row = dict(liga=liga, equipo=rr.equipo, nombre=name, conferencia=cf, division=dv, rank_poder=k,
                       ataque=f(rr.ataque, 2), defensa=f(rr.defensa, 2), neto=f(rr.neto, 2),
                       elo=f(el.rating(rr.equipo), 0), record=st.get("G-P"), pct=f(st.get("%")),
                       pct_pitag=f(st.get("% pitag.")), suerte=f(st.get("suerte"), 3),
                       anota=f(st.get("anota"), 1), recibe=f(st.get("recibe"), 1),
                       racha=st.get("racha"), ultimos=st.get(f"últ.{5 if s == 'nfl' else 10}"),
                       ats=st.get("ATS"))
            p = proj_by.get(rr.equipo)
            if p:
                row.update({k2: v for k2, v in p.items() if k2 not in ("liga", "equipo")})
            ranking.append(row)
        ren = {"pts/equipo": "pts_equipo", "total/juego": "total_juego", "local gana": "local_gana",
               "margen local": "margen_local", "juegos 1 carrera": "un_tanto", "por 1 gol": "un_tanto", "por ≤3 pts": "un_tanto",
               "local cubre": "local_cubre", "favorito gana": "favorito_gana", "más (over)": "mas_over"}
        for t in league_summary(s, dfp).reset_index().to_dict("records"):
            temporadas.append({"liga": liga, **{ren.get(k2, k2): (f(v) if isinstance(v, float) else v)
                                                for k2, v in t.items()}})
        # estado de la liga
        post = dfp[(dfp.season == season) & (dfp.stype == "post")]
        campeon = None
        if s in ("mlb", "lmb") and len(post):   # Serie Mundial / Serie del Rey
            last = post.iloc[-1]
            # el campeón es quien ganó más juegos de la última serie
            fin = post[((post.home == last.home) & (post.away == last.away)) | ((post.home == last.away) & (post.away == last.home))]
            fin = fin[fin.date >= fin.date.max() - pd.Timedelta(days=12)]
            wa = ((fin.home == last.home) & (fin.hp > fin.ap)).sum() + ((fin.away == last.home) & (fin.ap > fin.hp)).sum()
            campeon_abr = last.home if wa > len(fin) - wa else last.away
            campeon = team_label(campeon_abr, s)
            serie = f"{max(wa, len(fin) - wa)}-{min(wa, len(fin) - wa)}"
        ligas.append(dict(liga=liga, temporada=season_label(s, season), juegos_proximos=n_up,
                          juegos_restantes=int(n_rest), ultimo_jugado=f"{dfp.date.max():%Y-%m-%d}",
                          entrenado_con=len(dfp), localia=f(rm.hfa, 2), sigma_margen=f(rm.sigma_m, 1),
                          unidad=c["unit"], temporada_baja=n_up == 0,
                          campeon=campeon, serie_final=serie if campeon else None,
                          sims=a.sims if s in ("nba", "nfl") else None,
                          desde=f"{hoy:%Y-%m-%d}", hasta=f"{hoy + pd.Timedelta(days=dias - 1):%Y-%m-%d}"))
        if s == "mlb" and rm.pitch:
            ps = pd.Series(rm.pitch)
            ps = ps[[rm.pitch_n.get(k, 0) >= 15 for k in ps.index]].sort_values()
            for k, (nm, v) in enumerate(list(ps.head(15).items()), 1):
                abridores.append(dict(liga="MLB", orden=k, abridor=nm.title(), efecto=f(v, 2),
                                      aperturas=int(rm.pitch_n.get(nm, 0)), grupo="mejores"))
            for k, (nm, v) in enumerate(list(ps.tail(10)[::-1].items()), 1):
                abridores.append(dict(liga="MLB", orden=k, abridor=nm.title(), efecto=f(v, 2),
                                      aperturas=int(rm.pitch_n.get(nm, 0)), grupo="peores"))
        print(f"{liga}: {n_up} juegos próximos, {n_rest} restantes simulados, {len(rt)} equipos", flush=True)

    files = dict(juegos=juegos, margenes=margenes, totales=totales, ranking=ranking, victorias=victorias,
                 temporadas=temporadas, ligas=ligas, abridores=abridores)
    for k, v in files.items():
        (OUT / f"{k}.json").write_text(json.dumps(v, ensure_ascii=False, separators=(",", ":"), default=str),
                                       encoding="utf-8")
        print(f"  {k}.json: {len(v)} filas, {(OUT / f'{k}.json').stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
