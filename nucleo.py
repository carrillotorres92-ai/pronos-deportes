#!/usr/bin/env python3
"""Pronóstico de un juego, común al export, a los menús y al backtest del dashboard.

Une en un solo lugar lo que antes se calculaba por separado (y daba números distintos en
juegos.json y mercados.json):
  1. Medias de anotación del modelo de ratings (+ ajuste por lo que se juega cada equipo).
  2. Probabilidad de victoria: ensamble ratings/Elo.
  3. Mercado (NFL con nflverse; NBA, NHL y MLB con los momios de ESPN de deportes_momios.py):
     mezcla la probabilidad con el moneyline sin margen y el margen/total con el spread y el
     total del mercado (en NHL y MLB solo el total, que escala las medias de los dos equipos).
     Los pesos se ajustan con `python deportes/nucleo.py --ajustar --ligas nba nhl mlb` en
     temporadas pasadas (walk-forward).
  4. Coherencia: desplaza la media del margen para que P(gana local) de la distribución del
     margen (hándicap, rangos de margen, puntos por equipo) sea la misma que la del ganador.
"""
import argparse
import json
import math
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.special import expit, logit
from scipy.stats import norm

AQUI = Path(__file__).resolve().parent
os.environ.setdefault("DEPORTES_DATA_DIR", str(AQUI.parent / "deportes_data"))
sys.path.insert(0, str(Path.home() / ".claude/skills/deportes-predictor/scripts"))
sys.path.insert(0, str(AQUI))

from common import GOLES, no_vig  # noqa: E402
from models import Outcome, ensemble  # noqa: E402

import motivacion  # noqa: E402

PESOS = AQUI / "mercado_pesos.json"
# peso del mercado en probabilidad (logit), margen y total; 0 = solo el modelo
SIN_MERCADO = dict(w_p=0.0, w_m=0.0, w_t=0.0)
TOPE = 0.85


def pesos(s):
    try:
        return {**SIN_MERCADO, **json.loads(PESOS.read_text(encoding="utf-8")).get(s, {})}
    except Exception:  # noqa: BLE001
        return dict(SIN_MERCADO)


def p_normal(m, sd):
    """P(gana local) con margen ~ Normal discretizada; el empate en el tiempo regular se
    reparte 52/48 como en models.Ratings._p_home_vec."""
    return 1 - norm.cdf((0.5 - m) / sd) + 0.52 * (norm.cdf((0.5 - m) / sd) - norm.cdf((-0.5 - m) / sd))


def margen_para(p, sd):
    p = min(max(p, 1e-4), 1 - 1e-4)
    return brentq(lambda m: p_normal(m, sd) - p, -80, 80)


def pronostico(s, g, rm, el, w, est=None, mercado=True, coherente=True, W=None):
    """Devuelve dict con p (final), pe, pr, pm (mercado), mh, ma, o (Outcome coherente), adj, eh, ea."""
    mh, ma = rm.means(g.home, g.away, g.neutral, g.home_rest, g.away_rest, g.home_sp, g.away_sp)
    adj, eh, ea = motivacion.ajuste(s, est or {}, g.home, g.away)
    if adj:
        mh, ma = max(mh + adj / 2, 0.5), max(ma - adj / 2, 0.5)
    pr = Outcome(s, mh, ma, rm, g.neutral).p_home()
    if adj:
        ppe = motivacion.efectos(s).get("_pts_por_elo") or 0.045
        d = el.rating(g.home) - el.rating(g.away) + (0 if g.neutral else el.hfa) + adj / ppe
        pe = float(expit(el.a + el.b * d / 100.0))
    else:
        pe = el.prob(g.home, g.away, g.neutral)
    p = ensemble(pr, pe, w)
    W = W or pesos(s)
    pm = no_vig(g.ml_home, g.ml_away) if mercado else None
    marg, tot = mh - ma, mh + ma
    if mercado:
        if pm is not None and W["w_p"]:
            p = float(expit((1 - W["w_p"]) * logit(min(max(p, 1e-4), 1 - 1e-4)) + W["w_p"] * logit(pm)))
        # en NHL y MLB el "spread" es la línea fija de ±1.5 (puck/run line): no dice el margen esperado
        if s not in GOLES and pd.notna(g.spread) and W["w_m"]:
            marg = (1 - W["w_m"]) * marg + W["w_m"] * (-float(g.spread))
        if pd.notna(g.total_line) and W["w_t"]:
            tot = (1 - W["w_t"]) * tot + W["w_t"] * float(g.total_line)
    if coherente and s not in GOLES:
        marg = margen_para(p, rm.sigma_m)
    if s not in GOLES:
        mh, ma = (tot + marg) / 2, (tot - marg) / 2
    elif tot != mh + ma:   # pocos tantos: el total del mercado escala las medias de los dos equipos
        k = tot / (mh + ma)
        mh, ma = mh * k, ma * k
    o = Outcome(s, mh, ma, rm, g.neutral)
    o.mh, o.ma = mh, ma
    if s in GOLES:
        o.sm = rm.sigma_m
    return dict(p=p, pe=pe, pr=pr, pm=pm, mh=mh, ma=ma, o=o, adj=adj, eh=eh, ea=ea)


# ------------------------------ ajuste de pesos ------------------------------ #
# liga: (inicio del walk-forward, temporada de ajuste). La temporada siguiente queda como prueba.
AJUSTE = {"nfl": ("2024-09-01", 2024), "nba": ("2024-10-22", 2025), "nhl": ("2024-10-04", 2025),
          "mlb": ("2025-03-18", 2025)}


def ajustar(ligas=("nfl",)):
    """Walk-forward: entrena cada semana con lo anterior y ajusta los pesos del mercado en la temporada
    de ajuste; reporta la siguiente como prueba independiente. Conserva las ligas no recalculadas."""
    from common import cfg, load, played
    from models import Elo, Ratings
    from scipy.optimize import minimize_scalar
    try:
        res = json.loads(PESOS.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        res = {}
    for s in ligas:
        c = cfg(s)
        inicio, temp = AJUSTE[s]
        df = played(load(s))
        t0, rows = pd.Timestamp(inicio), []
        while t0 <= df.date.max():
            t1 = t0 + pd.Timedelta(days=7)
            win = df[(df.date >= t0) & (df.date < t1)]
            tr = df[df.date < t0]
            if len(win) and win.ml_home.notna().any() and len(tr) >= 300:   # sin historia suficiente no se evalúa
                rm, el = Ratings(s).fit(tr, ref_date=t0), Elo(s).fit(tr)
                for g in win.itertuples():
                    if pd.isna(g.ml_home):
                        continue
                    r = pronostico(s, g, rm, el, c["w_ratings"], mercado=False, coherente=False)
                    rows.append(dict(date=g.date, season=g.season, y=float(g.hp > g.ap), margin=g.hp - g.ap,
                                     total=g.hp + g.ap, p=r["p"], pm=no_vig(g.ml_home, g.ml_away),
                                     mm=r["mh"] - r["ma"], tm=r["mh"] + r["ma"], sp=g.spread, tl=g.total_line,
                                     sd_m=rm.sigma_m, sd_t=rm.sigma_t))
            t0 = t1
        R = pd.DataFrame(rows)
        R = R[(R.margin != 0) & R.pm.notna()]
        fit, test = R[R.season == temp], R[R.season > temp]
        pocos = s in GOLES

        def ll(wp, D):
            q = expit((1 - wp) * logit(D.p.clip(1e-4, 1 - 1e-4)) + wp * logit(D.pm.astype(float)))
            return float(-(D.y * np.log(q) + (1 - D.y) * np.log(1 - q)).mean())

        def nll_norm(x, mu, sd):  # error de margen/total con la normal discretizada
            return float(-np.log(norm.cdf(x + .5, mu, sd) - norm.cdf(x - .5, mu, sd) + 1e-12).mean())

        def llm(wm, D):
            D = D[D.sp.notna()]
            return nll_norm(D.margin, (1 - wm) * D.mm + wm * (-D.sp), D.sd_m) if len(D) else float("nan")

        def llt(wt, D):
            D = D[D.tl.notna()]
            return nll_norm(D.total, (1 - wt) * D.tm + wt * D.tl, D.sd_t) if len(D) else float("nan")

        wp = minimize_scalar(lambda x: ll(x, fit), bounds=(0, 1), method="bounded").x
        wm = 0.0 if pocos else minimize_scalar(lambda x: llm(x, fit), bounds=(0, 1), method="bounded").x
        wt = minimize_scalar(lambda x: llt(x, fit), bounds=(0, 1), method="bounded").x
        # tope: aun cuando el mercado domina se conserva algo de la señal propia del modelo
        res[s] = dict(w_p=round(min(wp, TOPE), 3), w_m=round(min(wm, TOPE), 3), w_t=round(min(wt, TOPE), 3),
                      nota=f"óptimo walk-forward {temp}: {wp:.2f}/{wm:.2f}/{wt:.2f}; tope {TOPE}; "
                           f"prueba {len(test)} juegos: log loss modelo {ll(0, test):.4f}, mercado {ll(1, test):.4f}, "
                           f"mezcla {ll(min(wp, TOPE), test):.4f}")
        grid = (0, .25, .5, .7, .8, .9, 1)
        print("  prueba por peso (prob · margen · total): " +
              "  ".join(f"{x:.2f}: {ll(x, test):.4f}/{llm(x, test):.4f}/{llt(x, test):.4f}" for x in grid))
        print(f"{s.upper()}: ajuste {len(fit)} juegos ({temp}), prueba {len(test)} juegos (siguientes)")
        print(f"  probabilidad: w={wp:.2f}  log loss prueba modelo {ll(0, test):.4f} · mercado {ll(1, test):.4f} · mezcla {ll(min(wp, TOPE), test):.4f}")
        if not pocos:
            print(f"  margen:       w={wm:.2f}  nll prueba modelo {llm(0, test):.4f} · mercado {llm(1, test):.4f} · mezcla {llm(min(wm, TOPE), test):.4f}")
        print(f"  total:        w={wt:.2f}  nll prueba modelo {llt(0, test):.4f} · mercado {llt(1, test):.4f} · mezcla {llt(min(wt, TOPE), test):.4f}")
    PESOS.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"→ {PESOS}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--ajustar", action="store_true")
    ap.add_argument("--ligas", nargs="+", default=["nfl"], choices=list(AJUSTE))
    a = ap.parse_args()
    if a.ajustar:
        ajustar(a.ligas)
