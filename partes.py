#!/usr/bin/env python3
"""Divide los JSON grandes del dashboard en partes de menos de 900 KB.

Cada archivo que se sube al dashboard debe pesar menos de 1 MB (si no, el artefacto no se
puede compartir públicamente). La página une las partes con dash.calc, así que el número de
partes de cada archivo es fijo: las que sobran se escriben vacías ([]).

Correr después de deportes_menus.py:
    python deportes/partes.py
Escribe dashboard_datos/<nombre>_<i>.json; los archivos completos se quedan solo en local.
"""
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent / "dashboard_datos"
PARTES = {"mercados": 12, "juegos": 2, "analisis": 2}       # debe coincidir con los dash.calc de pagina/app1.js
TOPE = 900 * 1024
QUITAR = {"mercados": ("local", "visitante", "inicio")}   # la página los toma de juegos


def dividir(nombre, n):
    filas = json.loads((OUT / f"{nombre}.json").read_text(encoding="utf-8"))
    for k in QUITAR.get(nombre, ()):
        for r in filas:
            r.pop(k, None)
    partes, cur, size = [], [], 2
    for r in filas:
        b = len(json.dumps(r, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) + 1
        if cur and size + b > TOPE:
            partes.append(cur)
            cur, size = [], 2
        cur.append(r)
        size += b
    partes.append(cur)
    if len(partes) > n:
        sys.exit(f"ERROR: {nombre}.json necesita {len(partes)} partes y la página une {n}. "
                 f"Sube PARTES['{nombre}'] aquí y en el dash.calc de pagina/app1.js.")
    partes += [[] for _ in range(n - len(partes))]
    for i, p in enumerate(partes, 1):
        f = OUT / f"{nombre}_{i}.json"
        f.write_text(json.dumps(p, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"  {f.name}: {len(p)} filas, {f.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    for nombre, n in PARTES.items():
        dividir(nombre, n)
    grandes = [f.name for f in OUT.glob("*.json") if f.stat().st_size > TOPE and f.stem not in PARTES]
    if grandes:
        print("AVISO: archivos de más de 900 KB que no se dividen: " + ", ".join(grandes))
