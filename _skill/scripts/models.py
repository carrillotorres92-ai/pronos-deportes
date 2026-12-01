"""Modelos de pronóstico para NBA, NFL y MLB.

1. Elo con margen de victoria (estilo FiveThirtyEight), regresión a la media entre
   temporadas y calibración logística ajustada a los datos de cada liga.
2. Ratings de ataque/defensa por mínimos cuadrados ponderados con ridge
   (puntos anotados = media + localía + ataque propio + defensa rival + contexto),
   con decaimiento temporal. Contexto: descanso (NBA back-to-back, NFL bye/jueves) y,
   en MLB, el lanzador abridor rival como efecto propio.
   De la media de cada equipo sale la distribución del marcador:
     NBA/NFL: margen y total ~ Normal discretizada (σ estimada de los residuos)
     MLB: carreras de cada equipo ~ Binomial Negativa (dispersión estimada)
3. Ensamble: p = w·ratings + (1−w)·Elo.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import scipy.sparse as sp
from scipy.optimize import minimize
from scipy.sparse.linalg import spsolve
from scipy.special import expit
from scipy.stats import nbinom, norm

from common import GOLES, cfg


# ================================ Elo ===================================== #
class Elo:
    def __init__(self, sport: str):
        c = cfg(sport)
        self.sport = sport
        self.k, self.hfa, self.regress, self.mov = c["elo_k"], c["elo_hfa"], c["elo_regress"], c["elo_mov"]

    def _mult(self, mov: float, diff_w: float) -> float:
        m = abs(mov)
        if self.mov == "nba":
            return ((m + 3) ** 0.8) / (7.5 + 0.006 * diff_w)
        if self.mov == "nfl":
            return math.log(m + 1) * 2.2 / (0.001 * diff_w + 2.2)
        return (1 + 0.5 * math.log(max(m, 1))) * 2.2 / (0.001 * diff_w + 2.2)

    def fit(self, df: pd.DataFrame):
        df = df.dropna(subset=["hp", "ap"]).sort_values("date", kind="stable")
        r: dict[str, float] = {}
        diffs, ys = [], []
        last = None
        start = df["date"].min()
        for g in df.itertuples(index=False):
            if last is not None and g.season != last:
                mean = np.mean(list(r.values()))
                r = {t: v + self.regress * (mean - v) for t, v in r.items()}
            last = g.season
            rh, ra = r.setdefault(g.home, 1500.0), r.setdefault(g.away, 1500.0)
            d = rh - ra + (0 if g.neutral else self.hfa)
            mov = g.hp - g.ap
            if (g.date - start).days > 150:
                diffs.append(d)
                ys.append(1.0 if mov > 0 else 0.0 if mov < 0 else 0.5)
            exp = 1 / (1 + 10 ** (-d / 400))
            res = 1.0 if mov > 0 else 0.0 if mov < 0 else 0.5
            diff_w = d if mov > 0 else -d
            delta = self.k * self._mult(mov, diff_w) * (res - exp) if mov != 0 else self.k * (res - exp)
            r[g.home], r[g.away] = rh + delta, ra - delta
        self.ratings = r
        self._calibrate(np.array(diffs), np.array(ys))
        return self

    def _calibrate(self, d, y):
        self.a, self.b = 0.0, math.log(10) / 4  # equivale a la fórmula Elo estándar (d/100)
        if len(d) < 200:
            return
        x = d / 100.0

        def nll(p):
            q = np.clip(expit(p[0] + p[1] * x), 1e-9, 1 - 1e-9)
            return -(y * np.log(q) + (1 - y) * np.log(1 - q)).sum()

        res = minimize(nll, [self.a, self.b], method="Nelder-Mead")
        self.a, self.b = res.x

    def rating(self, t: str) -> float:
        return self.ratings.get(t, 1500.0)

    def prob(self, home: str, away: str, neutral: bool = False) -> float:
        d = self.rating(home) - self.rating(away) + (0 if neutral else self.hfa)
        return float(expit(self.a + self.b * d / 100.0))


# ============================ Ratings (WLS) =============================== #
def context_features(sport: str, own_rest, opp_rest) -> list[float]:
    """Variables de contexto para la anotación de un equipo."""
    def f(r):
        return np.nan_to_num(np.asarray(r, dtype=float), nan=99.0)
    o, p = f(own_rest), f(opp_rest)
    if sport in ("nba", "nhl"):
        return [(o == 1).astype(float), (p == 1).astype(float)]           # back-to-back
    if sport == "nfl":
        bye = lambda x: ((x >= 12) & (x <= 20)).astype(float)
        short = lambda x: (x <= 5).astype(float)
        return [bye(o), bye(p), short(o), short(p)]
    return []


CTX_NAMES = {"nba": ["b2b propio", "b2b rival"],
             "nfl": ["bye propio", "bye rival", "descanso corto propio", "descanso corto rival"],
             "mlb": [], "lmp": [], "lmb": [], "nhl": ["b2b propio", "b2b rival"]}


class Ratings:
    def __init__(self, sport: str, xi: float | None = None):
        self.sport = sport
        self.c = cfg(sport)
        self.xi = self.c["xi"] if xi is None else xi

    def fit(self, df: pd.DataFrame, ref_date=None):
        df = df.dropna(subset=["hp", "ap"])
        s = self.sport
        teams = sorted(set(df.home) | set(df.away))
        self.teams = teams
        ti = {t: i for i, t in enumerate(teams)}
        T = len(teams)
        use_p = self.c["ridge_pitcher"] is not None and df["home_sp"].notna().any()
        pitchers = sorted(set(df.home_sp.dropna()) | set(df.away_sp.dropna())) if use_p else []
        pi = {p: i for i, p in enumerate(pitchers)}
        P = len(pitchers)
        n = len(df)
        hn = (~df.neutral.to_numpy()).astype(float)
        ctx_h = context_features(s, df.home_rest, df.away_rest)
        ctx_a = context_features(s, df.away_rest, df.home_rest)
        C = len(ctx_h)
        # columnas: [mu, hfa, off(T), def(T), ctx(C), pitcher(P)]
        ncol = 2 + 2 * T + C + P
        h = df.home.map(ti).to_numpy()
        a = df.away.map(ti).to_numpy()

        rows, cols, vals = [], [], []

        def add(rix, cix, v):
            rows.extend(rix), cols.extend(cix), vals.extend(v)

        rh, ra = np.arange(n), np.arange(n, 2 * n)
        add(rh, np.zeros(n, int), np.ones(n)); add(ra, np.zeros(n, int), np.ones(n))
        add(rh, np.ones(n, int), hn)
        add(rh, 2 + h, np.ones(n)); add(ra, 2 + a, np.ones(n))                 # ataque
        add(rh, 2 + T + a, np.ones(n)); add(ra, 2 + T + h, np.ones(n))         # defensa rival
        for k in range(C):
            add(rh, np.full(n, 2 + 2 * T + k), ctx_h[k]); add(ra, np.full(n, 2 + 2 * T + k), ctx_a[k])
        if P:
            base = 2 + 2 * T + C
            for side_rows, col in ((rh, "away_sp"), (ra, "home_sp")):   # abridor rival
                idx = df[col].map(pi)
                ok = idx.notna().to_numpy()
                add(side_rows[ok], base + idx[ok].astype(int).to_numpy(), np.ones(ok.sum()))
        X = sp.csr_matrix((vals, (rows, cols)), shape=(2 * n, ncol))
        y = np.concatenate([df.hp.to_numpy(float), df.ap.to_numpy(float)])
        ref = pd.Timestamp(ref_date) if ref_date is not None else df.date.max()
        days = (ref - df.date).dt.days.clip(lower=0).to_numpy(float)
        w1 = np.exp(-self.xi * days)
        w = np.concatenate([w1, w1])
        lam = np.concatenate([[1e-6, 1e-6], np.full(2 * T, self.c["ridge_team"]),
                              np.full(C, self.c["ridge_cov"]),
                              np.full(P, self.c["ridge_pitcher"] or 0)])
        W = sp.diags(w)
        A = (X.T @ W @ X + sp.diags(lam)).tocsc()
        beta = spsolve(A, X.T @ (w * y))
        self.mu, self.hfa = beta[0], beta[1]
        self.off = dict(zip(teams, beta[2:2 + T]))
        self.dfn = dict(zip(teams, beta[2 + T:2 + 2 * T]))
        self.ctx = beta[2 + 2 * T:2 + 2 * T + C]
        self.pitch = dict(zip(pitchers, beta[2 + 2 * T + C:])) if P else {}
        self.pitch_n = pd.concat([df.home_sp, df.away_sp]).value_counts().to_dict() if P else {}

        pred = X @ beta
        ph, pa = pred[:n], pred[n:]
        rm = (df.hp.to_numpy() - df.ap.to_numpy()) - (ph - pa)
        rt = (df.hp.to_numpy() + df.ap.to_numpy()) - (ph + pa)
        infl = 1.04  # los residuos dentro de la muestra subestiman el error real
        self.sigma_m = float(np.sqrt(np.average(rm ** 2, weights=w1)) * infl)
        self.sigma_t = float(np.sqrt(np.average(rt ** 2, weights=w1)) * infl)
        if s in GOLES:
            res = y - pred
            m = np.average(pred, weights=w)
            v = np.average(res ** 2, weights=w) * infl ** 2
            self.nb_r = float(np.clip(m * m / max(v - m, 1e-3), 2.0, 200.0))
        # Corrección de localía en probabilidad de victoria (en MLB el local no batea la
        # 9.ª si va ganando, así que la ventaja en carreras subestima la ventaja en victorias)
        self.home_off = 0.0
        base = np.clip(self._p_home_vec(np.maximum(ph, 1.0), np.maximum(pa, 1.0)), 1e-6, 1 - 1e-6)
        won = np.where(df.hp > df.ap, 1.0, np.where(df.hp < df.ap, 0.0, 0.5))
        mask = hn > 0
        if mask.sum() > 100:
            lg = np.log(base[mask] / (1 - base[mask]))
            f = lambda c: np.average(expit(lg + c), weights=w1[mask]) - np.average(won[mask], weights=w1[mask])
            from scipy.optimize import brentq
            self.home_off = float(brentq(f, -1.5, 1.5))
        return self

    def _p_home_vec(self, mh, ma):
        if self.sport in GOLES:
            k = np.arange(31)
            r = self.nb_r
            pH = nbinom.pmf(k[None, :], r, (r / (r + mh))[:, None])
            pA = nbinom.pmf(k[None, :], r, (r / (r + ma))[:, None])
            cA = np.cumsum(pA, 1)
            gt = (pH[:, 1:] * cA[:, :-1]).sum(1)
            eq = (pH * pA).sum(1)
            return gt + 0.52 * eq
        m, s = mh - ma, self.sigma_m
        return 1 - norm.cdf((0.5 - m) / s) + 0.52 * (norm.cdf((0.5 - m) / s) - norm.cdf((-0.5 - m) / s))

    def p_home(self, mh, ma, neutral=False) -> float:
        p = float(np.clip(self._p_home_vec(np.array([mh]), np.array([ma]))[0], 1e-6, 1 - 1e-6))
        if neutral:
            return p
        return float(expit(math.log(p / (1 - p)) + self.home_off))

    def means(self, home, away, neutral=False, home_rest=np.nan, away_rest=np.nan,
              home_sp=None, away_sp=None):
        ch = np.array([float(x) for x in np.ravel(context_features(self.sport, [home_rest], [away_rest]))])
        ca = np.array([float(x) for x in np.ravel(context_features(self.sport, [away_rest], [home_rest]))])
        g = lambda d, t: d.get(t, 0.0)
        mh = self.mu + (0 if neutral else self.hfa) + g(self.off, home) + g(self.dfn, away) + ch @ self.ctx
        ma = self.mu + g(self.off, away) + g(self.dfn, home) + ca @ self.ctx
        if self.pitch:
            mh += self.pitch.get(away_sp, 0.0) if away_sp else 0.0
            ma += self.pitch.get(home_sp, 0.0) if home_sp else 0.0
        floor = 1.0 if self.sport in GOLES else 3.0
        return max(float(mh), floor), max(float(ma), floor)

    def table(self) -> pd.DataFrame:
        r = pd.DataFrame({"equipo": self.teams,
                          "ataque": [self.off[t] for t in self.teams],
                          "defensa": [-self.dfn[t] for t in self.teams]})
        r["neto"] = r.ataque + r.defensa
        return r.sort_values("neto", ascending=False).reset_index(drop=True)


# ======================= Distribuciones y mercados ======================== #
class Outcome:
    """Distribución del resultado a partir de las medias de cada equipo."""

    def __init__(self, sport, mh, ma, model: Ratings, neutral: bool = False):
        self.sport, self.mh, self.ma = sport, mh, ma
        self.model, self.neutral = model, neutral
        self.margin, self.total = mh - ma, mh + ma
        if sport in GOLES:
            r = model.nb_r
            k = np.arange(31)
            ph = nbinom.pmf(k, r, r / (r + mh))
            pa = nbinom.pmf(k, r, r / (r + ma))
            self.joint = np.outer(ph / ph.sum(), pa / pa.sum())
        else:
            self.sm, self.st = model.sigma_m, model.sigma_t

    def _p_margin_gt(self, x: float) -> float:
        """P(margen local > x); en ligas de puntos, margen entero (normal discretizada)."""
        if self.sport in GOLES:
            i, j = np.indices(self.joint.shape)
            return float(self.joint[(i - j) > x].sum())
        k = math.floor(x) + 1  # menor entero > x
        return float(1 - norm.cdf(k - 0.5, self.margin, self.sm))

    def _p_margin_eq(self, x: float) -> float:
        if x != int(x):
            return 0.0
        if self.sport in GOLES:
            i, j = np.indices(self.joint.shape)
            return float(self.joint[(i - j) == x].sum())
        return float(norm.cdf(x + 0.5, self.margin, self.sm) - norm.cdf(x - 0.5, self.margin, self.sm))

    def p_home(self) -> float:
        # empate al final del tiempo regular -> prórroga/extra innings; incluye corrección de localía
        return self.model.p_home(self.mh, self.ma, self.neutral)

    def cover(self, spread: float):
        """Línea del local (p.ej. -3.5). Devuelve (P local cubre, P push)."""
        push = self._p_margin_eq(-spread)
        return self._p_margin_gt(-spread), push

    def over(self, line: float):
        if self.sport in GOLES:
            i, j = np.indices(self.joint.shape)
            tot = i + j
            return float(self.joint[tot > line].sum()), float(self.joint[tot == line].sum())
        k = math.floor(line) + 1
        po = float(1 - norm.cdf(k - 0.5, self.total, self.st))
        push = float(norm.cdf(line + 0.5, self.total, self.st) - norm.cdf(line - 0.5, self.total, self.st)) \
            if line == int(line) else 0.0
        return po, push

    def fair_spread(self) -> float:
        return round(-self.margin * 2) / 2

    def fair_total(self) -> float:
        return round(self.total * 2) / 2

    def top_scores(self, n=5):
        if self.sport not in GOLES:
            return []
        flat = [((i, j), self.joint[i, j]) for i in range(15) for j in range(15) if i != j]
        flat.sort(key=lambda t: -t[1])
        return [(f"{i}-{j}", p) for (i, j), p in flat[:n]]


def ensemble(p_ratings: float, p_elo: float, w: float) -> float:
    return float(w * p_ratings + (1 - w) * p_elo)
