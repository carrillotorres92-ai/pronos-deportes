#!/usr/bin/env python3
"""Calibración por liga y mercado de otros deportes (5-dic-2026).

Lee el walk-forward de deportes_wf.py (_calib/wf_<liga>.csv.gz: probabilidad publicada sin ver el futuro y
si se cumplió) y:
  1. Ajusta q = sigmoide(a·logit(p) + lado·b) en los mercados de FAMILIAS, los únicos donde la corrección
     mejoró el log loss en las dos direcciones (aprendida con una mitad, juzgada con la otra):
       LMP total de carreras +1.0 % / +0.5 %, MLB total de carreras +0.2 % / +0.3 %,
       NHL marcador exacto +0.4 % / +0.6 %. En el resto (ganador, hándicap, totales de NBA/NFL/NHL…) no
       mejora: ya estaban calibrados. El ganador de la NCAA mejoraba en log loss, pero subía de más a los
       favoritos de 80–90 % (prometían 85 % y se cumplía 82–83 %), así que no se corrige.
     Escribe _calib/correcciones.json (lo usa deportes_menus.corregir_filas).
  2. Escribe dashboard_datos/calibracion_mercados.json: por liga × mercado × tramo de probabilidad del lado
     favorito, lo prometido frente a lo real (incluye las opciones por jugador, de jugadores_params.json).
  3. Agrega a dashboard_datos/fiabilidad.json lo prometido y lo real de «Alta confianza» (confianza.py).

    python calibracion_mercados.py
"""
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize

import confianza

AQUI = Path(__file__).resolve().parent
CAL = AQUI / "_calib"
OUT = AQUI / "dashboard_datos"
LIGA = {"nba": "NBA", "nfl": "NFL", "nhl": "NHL", "mlb": "MLB", "lmp": "LMP", "ncaam": "NCAAM", "ncaaw": "NCAAW"}
FAMILIAS = {("LMP", "Total de carreras"), ("MLB", "Total de carreras"), ("NHL", "Marcador exacto (con prórroga)"),
            # 9-dic-2026: entrenada con las temporadas anteriores y probada en la siguiente (log loss por juego,
            # scratchpad cal_wf.py): NCAA femenil hándicap z −2.8 y margen z −2.8, NHL total de goles z −2.2,
            # NCAA varonil hándicap z −2.1. En el hándicap el «lado» es quien da la línea (favorito).
            ("NCAAW", "Hándicap"), ("NCAAW", "Margen"), ("NHL", "Total de goles"), ("NCAAM", "Hándicap")}
LAM = 200.0          # encogimiento hacia «sin corrección» (a=1, b=0)
TOPE_B = 0.3
TRAMOS = [.5, .6, .7, .8, .9, 1.0]
E = 1e-4


def lado(code):
    k = code.split(":")
    if k[0] == "hc":   # 9-dic-2026: lado que da la línea (−1.5, −5.5…) frente al que la recibe
        x = float(k[2])
        return 1 if (k[1] == "L" and x < 0) or (k[1] == "V" and x > 0) else -1
    if k[0] in ("ml", "r3", "ot", "ba", "pi"):
        return 1 if k[1] in ("L", "S", "P") else -1
    if k[0] == "tot":
        return 1 if k[1] == "O" else -1
    if k[0] in ("pts", "eq"):
        return 1 if k[2] == "O" else -1
    return 0


def logit(p):
    p = np.clip(np.asarray(p, float), E, 1 - E)
    return np.log(p / (1 - p))


def ajustar(x, sg, y):
    sg = np.where(sg == 0, 1, sg)

    def f(t):
        q = np.clip(1 / (1 + np.exp(-(t[0] * x + t[1] * sg))), E, 1 - E)
        return -np.sum(y * np.log(q) + (1 - y) * np.log(1 - q)) + LAM * ((t[0] - 1) ** 2 + t[1] ** 2)
    a, b = minimize(f, [1.0, 0.0], method="Nelder-Mead").x
    return round(float(np.clip(a, 0.7, 1.3)), 4), round(float(np.clip(b, -TOPE_B, TOPE_B)), 4)


def tramo(p):
    i = min(int(np.searchsorted(TRAMOS, p, side="right")) - 1, len(TRAMOS) - 2)
    return f"{int(TRAMOS[i] * 100)}–{int(TRAMOS[i + 1] * 100)}%"


def main():
    corr, filas, ac = {}, [], {}
    for s, L in LIGA.items():
        f = CAL / f"wf_{s}.csv.gz"
        if not f.exists():
            continue
        R = pd.read_csv(f, parse_dates=["date"])
        for (lg, g) in FAMILIAS:
            if lg == L:
                X = R[R.grupo == g]
                if len(X) >= 500:
                    corr.setdefault(L, {})[g] = list(ajustar(logit(X.prob), X.code.map(lado).to_numpy(), X.y.to_numpy()))
        # tabla: lado favorito (opciones de 50 % o más)
        F = R[R.prob >= .5].copy()
        F["tramo"] = F.prob.map(tramo)
        for (g, t), x in F.groupby(["grupo", "tramo"]):
            if len(x) >= 30:
                filas.append(dict(liga=L, grupo=g, tramo=t, opciones=int(len(x)), prob_media=round(float(x.prob.mean()), 4),
                                  frecuencia_real=round(float(x.y.mean()), 4), desde=str(R.date.min().date()),
                                  hasta=str(R.date.max().date())))
        # «Alta confianza» con la regla vigente
        if L not in confianza.LIGAS_EXCLUIDAS:
            m = ((~R.grupo.isin(confianza.GRUPOS_FUERA)) & (~R.grupo.str.startswith("Jugador")) & R.base.notna()
                 & R.prob.between(confianza.PROB_MIN, confianza.PROB_MAX) & (R.prob >= R.base))
            X = R[m].assign(v=lambda d: d.prob - d.base)
            Esel = X.sort_values(["v", "prob"]).groupby("id").tail(1)
            ac[L] = dict(ac_juegos=int(len(Esel)), ac_cobertura=round(len(Esel) / max(R.id.nunique(), 1), 4),
                         ac_prob_media=round(float(Esel.prob.mean()), 4) if len(Esel) else None,
                         ac_acierto=round(float(Esel.y.mean()), 4) if len(Esel) else None)
        print(f"{L}: {R.id.nunique()} juegos · alta confianza {ac.get(L)}")
    # opciones por jugador (prueba de la temporada completa más reciente, jugadores.py --probar)
    pj = AQUI / "jugadores_params.json"
    if pj.exists():
        P = json.loads(pj.read_text(encoding="utf-8"))
        for s, d in P.items():
            for k, st in d.get("stats", {}).items():
                lab = (__import__("jugadores").STATS.get(s, {}).get(k) or (None, k))[1]
                for c in st.get("cal", []):
                    filas.append(dict(liga=s.upper(), grupo=f"Jugador · {lab}", tramo=c["tramo"], opciones=c["n"],
                                      prob_media=c["p"], frecuencia_real=c["y"], desde=f"temporada {d.get('temporada')}",
                                      hasta=None))
    for r in filas:
        r["diferencia"] = round(r["frecuencia_real"] - r["prob_media"], 4)
    (CAL / "correcciones.json").write_text(json.dumps(dict(
        nota="q = sigmoide(a·logit(p) + lado·b); lado +1 local/más/sí/par (en hándicap, quien da la línea), −1 el otro (calibracion_mercados.py)",
        ligas=corr), ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "calibracion_mercados.json").write_text(json.dumps(filas, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    fz = OUT / "fiabilidad.json"
    if fz.exists():
        fb = json.loads(fz.read_text(encoding="utf-8"))
        for r in fb:
            r.update(ac.get(r["liga"], dict(ac_juegos=None, ac_cobertura=None, ac_prob_media=None, ac_acierto=None)))
        fz.write_text(json.dumps(fb, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"correcciones: {corr}")
    print(f"calibracion_mercados.json: {len(filas)} filas")


if __name__ == "__main__":
    main()
