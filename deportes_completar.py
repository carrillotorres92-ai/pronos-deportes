#!/usr/bin/env python3
"""Completa con el scoreboard de ESPN los marcadores de los últimos días que la fuente principal
de la skill (hoopR para NBA, nflverse para NFL) todavía no publica. Correr después de fetch_data.py.

    python deportes/deportes_completar.py [--dias 3]
"""
import argparse
import json
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

AQUI = Path(__file__).resolve().parent
DATA = AQUI.parent / "deportes_data"
sys.path.insert(0, str(Path.home() / ".claude/skills/deportes-predictor/scripts"))
ESPN = {"nba": "basketball/nba", "nfl": "football/nfl",
        "ncaam": "basketball/mens-college-basketball", "ncaaw": "basketball/womens-college-basketball"}
# abreviaturas de ESPN que difieren de las de los datos
FIX = {"nfl": {"LAR": "LA", "WSH": "WAS"}, "nba": {}, "ncaam": {}, "ncaaw": {}}


def scoreboard(path, d):
    url = f"https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard?dates={d:%Y%m%d}&limit=500" + ("&groups=50" if "college" in path else "")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (pronosticos-dashboard)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias", type=int, default=3)
    a = ap.parse_args()
    hoy = date.today()
    for s, path in ESPN.items():
        p = DATA / f"{s.upper()}.csv"
        df = pd.read_csv(p, low_memory=False)
        fechas = pd.to_datetime(df["date"]).dt.date
        n = 0
        for k in range(1, a.dias + 1):
            d = hoy - timedelta(days=k)
            try:
                js = scoreboard(path, d)
            except Exception as e:  # noqa: BLE001
                print(f"  {s} {d}: {e}")
                continue
            for ev in js.get("events", []):
                if not ev["status"]["type"].get("completed"):
                    continue
                c = {x["homeAway"]: x for x in ev["competitions"][0]["competitors"]}
                h = FIX[s].get(c["home"]["team"]["abbreviation"], c["home"]["team"]["abbreviation"])
                v = FIX[s].get(c["away"]["team"]["abbreviation"], c["away"]["team"]["abbreviation"])
                m = (df["home"] == h) & (df["away"] == v) & df["hp"].isna() & \
                    (pd.Series(fechas).between(d - timedelta(days=1), d + timedelta(days=1)).to_numpy())
                if m.any():
                    df.loc[m, "hp"] = float(c["home"]["score"])
                    df.loc[m, "ap"] = float(c["away"]["score"])
                    n += int(m.sum())
        if n:
            df.to_csv(p, index=False)
        print(f"{s.upper()}: {n} marcadores completados con ESPN")


if __name__ == "__main__":
    main()
