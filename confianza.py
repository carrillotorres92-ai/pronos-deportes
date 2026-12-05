#!/usr/bin/env python3
"""Nivel «Alta confianza» de otros deportes: una selección por juego de 80–90 % (5-dic-2026).

La misma regla que el fútbol (pronos-fut/scripts/confianza.py), validada con el walk-forward de
deportes_wf.py (nov-2024 a dic-2026, 7 ligas, 950 mil opciones; regla vista en la 1ª mitad y
comprobada en la 2ª):
  - Probabilidad publicada entre PROB_MIN y PROB_MAX.
  - Solo si supera la frecuencia de la liga en ese mercado (prob ≥ base).
  - Entre las que quedan, la que más se aparta de la liga (prob − base).
  - Fuera: los grupos de GRUPOS_FUERA (sin casos suficientes de 80 %+ o con pocos aciertos: la prórroga
    de 81 % falló 2 de 2) y las opciones por jugador (sus líneas están en la mediana, casi nunca pasan de 70 %).
  - Ligas excluidas: LMP (7 casos de 84 % prometido en la 1ª mitad, 57 % reales) y LMB (sin prueba).

Resultado en la 2ª mitad (prometido → real, juegos con selección): NBA 84.4 → 85.4 % (17 %),
NFL 84.5 → 90.2 % (12 %), NHL 83.5 → 86.2 % (32 %), NCAA masculino 84.6 → 87.7 % (19 %),
NCAA femenino 84.9 → 90.2 % (25 %); MLB casi nunca llega a 80 %. Reporte: reportes/alta_confianza_deportes_2026-12-05.md.
"""
from __future__ import annotations

PROB_MIN, PROB_MAX = 0.80, 0.90
GRUPOS_FUERA = {"¿Habrá prórroga?", "Marcador exacto (con prórroga)", "Ganador y total", "Total de goles par o impar"}
LIGAS_EXCLUIDAS = {"LMP", "LMB"}


def elegible(r: dict) -> bool:
    g = r.get("grupo") or ""
    b = r.get("base")
    return (not g.startswith("Jugador") and g not in GRUPOS_FUERA and b is not None and b == b
            and PROB_MIN <= r["prob"] <= PROB_MAX and r["prob"] >= b)


def elegir(rows: list[dict], liga: str) -> dict | None:
    """rows: opciones de un juego ({grupo, mercado, code, prob, base}). Devuelve la elegida o None."""
    if liga in LIGAS_EXCLUIDAS:
        return None
    cands = [r for r in rows if elegible(r)]
    return max(cands, key=lambda r: (r["prob"] - r["base"], r["prob"]), default=None)


if __name__ == "__main__":
    s = [dict(grupo="Ganador", code="ml:L", prob=0.86, base=0.58), dict(grupo="Hándicap", code="hc:L:-1.5", prob=0.83, base=0.40),
         dict(grupo="¿Habrá prórroga?", code="ot:N", prob=0.85, base=0.77), dict(grupo="Jugador · Puntos", code="jp", prob=0.88, base=0.1),
         dict(grupo="Total de puntos", code="tot:U:250.5", prob=0.92, base=0.5)]
    assert elegir(s, "NBA")["code"] == "hc:L:-1.5"   # más ventaja sobre la liga; prórroga, jugador y >90 % fuera
    assert elegir(s, "LMP") is None
    print("ok")
