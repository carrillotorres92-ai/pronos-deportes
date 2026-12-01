#!/usr/bin/env python3
"""Qué se juega cada equipo al final de la temporada regular.

Con la tabla y el calendario que falta, clasifica a cada equipo en una fecha:
  - "eliminado":  ya no puede alcanzar la zona de clasificación (NBA: play-in, top 10 de su
                  conferencia; NFL: top 7 de su conferencia o ganar su división; MLB: top 6 de su liga).
  - "fijo":       su lugar en la tabla de su conferencia ya no puede cambiar (nadie lo alcanza y él
                  no alcanza a nadie); típico del equipo que descansa titulares.
  - "1.º seguro": ya aseguró el primer lugar de su conferencia (en NFL, el único descanso de 1.ª ronda).
  - None:         todavía se juega algo.
Las reglas ignoran los criterios de desempate (exigen ventaja estricta), así que solo marcan
casos que de verdad están decididos o a lo sumo dependen de un desempate.

    python deportes/motivacion.py --medir      # mide el efecto con las temporadas pasadas
"""
import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

AQUI = Path(__file__).resolve().parent
os.environ.setdefault("DEPORTES_DATA_DIR", str(AQUI.parent / "deportes_data"))
sys.path.insert(0, str(Path.home() / ".claude/skills/deportes-predictor/scripts"))

CORTE = {"nba": 10, "nfl": 7, "mlb": 6}
EFECTOS = AQUI / "motivacion_efectos.json"
# incertidumbre del valor por defecto (en puntos/carreras) para combinarlo con lo medido
PRIOR_SD = {"nba": 3.0, "nfl": 3.0, "mlb": 0.5}
# Efecto en puntos/carreras sobre el margen del equipo (negativo = rinde menos). Valores por
# defecto si no hay medición; motivacion.py --medir los reemplaza en motivacion_efectos.json.
DEFECTO = {"nba": {"eliminado": -2.0, "fijo": -3.0, "1.º seguro": -3.0},
           "nfl": {"eliminado": -1.0, "fijo": -4.0, "1.º seguro": -4.0},
           "mlb": {"eliminado": -0.1, "fijo": -0.2, "1.º seguro": -0.2}}


def conf_div(s, t):
    from deportes_export import conf_div as cd
    return cd(s, t)


def estados(s, season_df, fecha):
    """season_df: juegos de temporada regular de UNA temporada (jugados y por jugar).
    Devuelve {equipo: estado} con la tabla antes de `fecha`."""
    jug = season_df[(season_df.date < fecha) & season_df.hp.notna()]
    rest = season_df[(season_df.date >= fecha)]
    teams = sorted(set(season_df.home) | set(season_df.away))
    w = dict.fromkeys(teams, 0.0)
    for h, a, hp, ap in zip(jug.home, jug.away, jug.hp, jug.ap):
        if hp > ap:
            w[h] += 1
        elif ap > hp:
            w[a] += 1
        else:
            w[h] += .5; w[a] += .5
    left = dict.fromkeys(teams, 0)
    for t in pd.concat([rest.home, rest.away]):
        left[t] += 1
    mx = {t: w[t] + left[t] for t in teams}
    out = {}
    grupos = {}
    for t in teams:
        c, d = conf_div(s, t)
        if c is None:
            continue
        grupos.setdefault(c, []).append(t)
    for c, ts in grupos.items():
        n = CORTE[s]
        for t in ts:
            otros = [o for o in ts if o != t]
            # eliminado: al menos n rivales ya tienen más victorias que su máximo posible
            arriba = sum(w[o] > mx[t] for o in otros)
            elim = arriba >= n
            if s == "nfl" and elim:
                _, d = conf_div(s, t)
                div = [o for o in otros if conf_div(s, o)[1] == d]
                if not any(w[o] > mx[t] for o in div):   # aún puede ganar su división
                    elim = False
            if elim:
                out[t] = "eliminado"
                continue
            if left[t] == 0:
                continue
            # lugar fijo: cada rival está asegurado por encima o por debajo
            fijo = all(w[o] > mx[t] or mx[o] < w[t] for o in otros)
            if fijo:
                primero = all(mx[o] < w[t] for o in otros)
                out[t] = "1.º seguro" if primero else "fijo"
    return out


def estados_actuales(s, full, hoy):
    """Estados para la temporada en curso a la fecha `hoy` (solo temporada regular)."""
    if s not in CORTE:      # NCAA: todos llegan al torneo de su conferencia; no aplica
        return {}
    season = full[full.date < hoy + pd.Timedelta(days=1)].season.max() if len(full) else None
    sd = full[(full.season == season) & (full.stype == "reg")]
    if sd.empty or sd[sd.date >= hoy].hp.isna().sum() == 0:   # temporada terminada
        return {}
    # solo tiene sentido cuando quedan pocos juegos: si nadie está decidido devuelve {}
    return estados(s, sd, hoy)


def efectos(s):
    if s not in DEFECTO:
        return {}
    try:
        e = json.loads(EFECTOS.read_text(encoding="utf-8"))
        return {**DEFECTO[s], **{k: v["efecto"] for k, v in e.get(s, {}).items()}}
    except Exception:  # noqa: BLE001
        return DEFECTO[s]


def ajuste(s, estados_dict, home, away):
    """Puntos que se suman al margen del local por lo que se juega cada equipo."""
    e = efectos(s)
    eh, ea = estados_dict.get(home), estados_dict.get(away)
    return (e.get(eh, 0.0) if eh else 0.0) - (e.get(ea, 0.0) if ea else 0.0), eh, ea


# ------------------------------- medición ---------------------------------- #
def medir():
    from common import cfg, load, played
    from models import Elo
    res = {}
    for s in ("nba", "nfl", "mlb"):
        full = load(s)
        dfp = played(full).sort_values("date", kind="stable")
        el = Elo(s)
        c = cfg(s)
        r, last, pre = {}, None, []
        for g in dfp.itertuples(index=False):
            if last is not None and g.season != last:
                m = np.mean(list(r.values()))
                r = {t: v + el.regress * (m - v) for t, v in r.items()}
            last = g.season
            rh, ra = r.setdefault(g.home, 1500.0), r.setdefault(g.away, 1500.0)
            d = rh - ra + (0 if g.neutral else el.hfa)
            pre.append(d)
            mov = g.hp - g.ap
            exp = 1 / (1 + 10 ** (-d / 400))
            rs = 1.0 if mov > 0 else 0.0 if mov < 0 else 0.5
            dw = d if mov > 0 else -d
            delta = el.k * el._mult(mov, dw) * (rs - exp) if mov != 0 else el.k * (rs - exp)
            r[g.home], r[g.away] = rh + delta, ra - delta
        dfp = dfp.assign(elo_d=pre, mov=dfp.hp - dfp.ap)
        temporadas = sorted(dfp.season.unique())
        filas = []
        for season in temporadas:     # en la 1.ª el Elo arranca en frío, pero al final ya convergió
            sd = full[(full.season == season) & (full.stype == "reg")]
            if sd.hp.isna().mean() > 0.02:                 # temporada en curso: sin datos de cierre
                continue
            sd = sd[sd.hp.notna()]                         # juegos suspendidos no cuentan
            jd = dfp[(dfp.season == season) & (dfp.stype == "reg")]
            for fecha, grp in jd.groupby("date"):
                st = estados(s, sd, fecha)
                for g in grp.itertuples(index=False):
                    filas.append(dict(elo_d=g.elo_d, mov=g.mov, eh=st.get(g.home), ea=st.get(g.away)))
        X = pd.DataFrame(filas)
        cats = ["eliminado", "fijo", "1.º seguro"]
        A = np.column_stack([np.ones(len(X)), X.elo_d] +
                            [(X.eh == k).astype(float) - (X.ea == k).astype(float) for k in cats])
        y = X["mov"].to_numpy(float)
        beta, *_ = np.linalg.lstsq(A, y, rcond=None)
        resid = y - A @ beta
        s2 = resid.var(ddof=A.shape[1])
        cov = s2 * np.linalg.pinv(A.T @ A)
        se = np.sqrt(np.diag(cov))
        res[s] = {}
        print(f"\n{s.upper()}  juegos={len(X)}  pts por 100 Elo={beta[1] * 100:.2f}")
        for k, cat in enumerate(cats):
            n = int(((X.eh == cat) | (X.ea == cat)).sum())
            b, e = beta[2 + k], se[2 + k]
            # contracción hacia el valor por defecto según la precisión de la medición
            prior, prior_sd = DEFECTO[s][cat], PRIOR_SD[s]
            wgt = (1 / e ** 2) / (1 / e ** 2 + 1 / prior_sd ** 2) if n else 0.0
            ef = wgt * b + (1 - wgt) * prior if n else prior
            res[s][cat] = dict(n=n, medido=round(float(b), 2), ee=round(float(e), 2) if n else None,
                               efecto=round(float(ef), 2))
            print(f"  {cat:11s} n={n:4d}  medido={b:+.2f} ± {e:.2f}  → usado {ef:+.2f}")
        res[s]["_pts_por_elo"] = dict(efecto=round(float(beta[1]), 5))
    EFECTOS.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n→ {EFECTOS}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--medir", action="store_true")
    a = ap.parse_args()
    if a.medir:
        medir()
