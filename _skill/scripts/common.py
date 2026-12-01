"""Configuración por deporte, rutas, lectura/escritura de datos y búsqueda de equipos.

Formato normalizado de un juego (una fila; los juegos futuros tienen hp/ap vacíos):
    date, season, stype (reg/post), home, away, hp, ap, neutral,
    spread (línea del local, negativa = favorito), total_line, ml_home, ml_away (americanas),
    home_sp, away_sp (solo MLB: abridores)
"""
from __future__ import annotations

import difflib
import os
import sys
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(os.environ.get("DEPORTES_DATA_DIR", Path.cwd() / "deportes_data"))

# Parámetros por deporte. Los valores se eligieron con la literatura (FiveThirtyEight,
# Glickman & Stern, Pythagorean expectation) y se ajustaron con backtest.py sobre la
# temporada 2024/2024-25 (datos reales), dejando la siguiente como prueba independiente.
SPORTS = {
    "nba": dict(
        name="NBA", unit="puntos",
        elo_k=20, elo_hfa=70, elo_regress=0.25, elo_mov="nba",
        xi=0.012,            # decaimiento por día (vida media ≈ 58 días)
        ridge_team=3.0, ridge_cov=30.0, ridge_pitcher=None,
        sigma_margin=12.0, sigma_total=18.0, discrete=True,
        pyth_exp=14.0, w_ratings=0.6, refit_days=7,
    ),
    "nfl": dict(
        name="NFL", unit="puntos",
        elo_k=20, elo_hfa=40, elo_regress=1 / 3, elo_mov="nfl",
        xi=0.005,            # vida media ≈ 140 días
        ridge_team=3.0, ridge_cov=30.0, ridge_pitcher=None,
        sigma_margin=13.5, sigma_total=13.5, discrete=True,
        pyth_exp=2.37, w_ratings=0.35, refit_days=7,
    ),
    "mlb": dict(
        name="MLB", unit="carreras",
        elo_k=4, elo_hfa=24, elo_regress=1 / 3, elo_mov="mlb",
        xi=0.003,            # vida media ≈ 230 días
        ridge_team=55.0, ridge_cov=50.0, ridge_pitcher=25.0,
        sigma_margin=None, sigma_total=None, discrete=True,
        pyth_exp=1.83, w_ratings=0.6, refit_days=7,
    ),
    # NHL: pocos goles -> binomial negativa por equipo como la MLB; el empate al final del
    # tiempo regular se decide en prórroga o penales (el marcador final ya los incluye).
    "nhl": dict(
        name="NHL", unit="goles",
        elo_k=6, elo_hfa=20, elo_regress=0.35, elo_mov="mlb",
        xi=0.004,            # ajustado con backtest 2025-26 (la NHL es muy pareja: ~55% de acierto)
        ridge_team=30.0, ridge_cov=50.0, ridge_pitcher=None,
        sigma_margin=None, sigma_total=None, discrete=True,
        pyth_exp=2.1, w_ratings=0.8, refit_days=7,
    ),
    # Basquetbol universitario (NCAA División I, ~365 equipos, ~31 juegos por temporada).
    # Mucha rotación de plantilla entre temporadas (regreso a la media mayor) y pocas
    # conexiones entre conferencias, por eso más contracción en los ratings.
    "ncaam": dict(
        name="NCAA masculino", unit="puntos",
        elo_k=30, elo_hfa=90, elo_regress=0.4, elo_mov="nba",
        xi=0.003,            # vida media ≈ 230 días (ajustado con backtest 2025-26)
        ridge_team=6.0, ridge_cov=30.0, ridge_pitcher=None,
        sigma_margin=11.0, sigma_total=17.0, discrete=True,
        pyth_exp=11.5, w_ratings=0.7, refit_days=7,
    ),
    "ncaaw": dict(
        name="NCAA femenino", unit="puntos",
        elo_k=30, elo_hfa=90, elo_regress=0.35, elo_mov="nba",
        xi=0.003,            # vida media ≈ 230 días (ajustado con backtest 2025-26)
        ridge_team=6.0, ridge_cov=30.0, ridge_pitcher=None,
        sigma_margin=11.0, sigma_total=15.0, discrete=True,
        pyth_exp=10.0, w_ratings=0.6, refit_days=7,
    ),
    # Liga Mexicana del Pacífico (beisbol invernal, oct-ene, 10 equipos, ~68 juegos de temporada
    # regular). Carreras con binomial negativa como la MLB, sin abridores (la fuente no los trae).
    # Las plantillas cambian mucho entre temporadas y durante la temporada (refuerzos, importados).
    "lmp": dict(
        name="LMP", unit="carreras",
        # ajustado con backtest walk-forward 2025-26 y 2026-27 (log loss ~0.68: liga muy pareja)
        elo_k=4, elo_hfa=24, elo_regress=0.4, elo_mov="mlb",
        xi=0.001,            # memoria larga: la fuerza de cada franquicia persiste entre temporadas
        ridge_team=20.0, ridge_cov=50.0, ridge_pitcher=None,
        sigma_margin=None, sigma_total=None, discrete=True,
        pyth_exp=1.83, w_ratings=0.8, refit_days=7,
    ),
    # Liga Mexicana de Beisbol (verano, abr-sep, 20 equipos en zonas Norte y Sur, ~96 juegos de
    # temporada regular). Carreras con binomial negativa; sin abridores ni momios en la fuente.
    # Ajustado con backtest walk-forward 2025 y 2026 (log loss ~0.675-0.68; acierto ~57%). Las dos
    # temporadas no coinciden en el peso óptimo (2025 prefiere ratings, 2026 Elo): w=0.5.
    "lmb": dict(
        name="LMB", unit="carreras",
        elo_k=4, elo_hfa=24, elo_regress=0.4, elo_mov="mlb",
        xi=0.003,            # vida media ≈ 230 días
        ridge_team=20.0, ridge_cov=50.0, ridge_pitcher=None,
        sigma_margin=None, sigma_total=None, discrete=True,
        pyth_exp=1.83, w_ratings=0.5, refit_days=7,
    ),
}

COLUMNS = ["date", "season", "stype", "home", "away", "hp", "ap", "neutral",
           "spread", "total_line", "ml_home", "ml_away", "home_sp", "away_sp", "ot"]
# deportes de pocos tantos: marcador con binomial negativa por equipo (no normal)
GOLES = ("mlb", "nhl", "lmp", "lmb")


def cfg(sport: str) -> dict:
    s = sport.lower()
    if s not in SPORTS:
        sys.exit(f"Deporte '{sport}' no soportado. Usa: {', '.join(SPORTS)}")
    return SPORTS[s]


def season_label(sport: str, season) -> str:
    """NBA, NHL, NCAA y LMP guardan la temporada por año de cierre (2027 = 2026-27)."""
    season = int(season)
    return f"{season - 1}-{str(season)[2:]}" if sport.lower() in ("nba", "ncaam", "ncaaw", "nhl", "lmp") else str(season)


def data_path(sport: str) -> Path:
    return DATA_DIR / f"{sport.upper()}.csv"


def finalize(df: pd.DataFrame) -> pd.DataFrame:
    for c in COLUMNS:
        if c not in df.columns:
            df[c] = np.nan
    df = df[COLUMNS].copy()
    df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None).dt.normalize()
    df["neutral"] = df["neutral"].fillna(False).astype(bool)
    for c in ("hp", "ap", "spread", "total_line", "ml_home", "ml_away"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.sort_values("date", kind="stable").reset_index(drop=True)


def load(sport: str) -> pd.DataFrame:
    p = data_path(sport)
    if not p.exists():
        sys.exit(f"No hay datos de {sport.upper()}. Ejecuta primero: "
                 f"python scripts/fetch_data.py --sport {sport.lower()}")
    df = pd.read_csv(p, parse_dates=["date"], low_memory=False)
    for c in ("home_sp", "away_sp"):
        df[c] = df[c].where(df[c].notna(), None)
    return add_rest(df)


def played(df: pd.DataFrame) -> pd.DataFrame:
    return df.dropna(subset=["hp", "ap"]).copy()


def upcoming(df: pd.DataFrame, days: int = 7, start=None) -> pd.DataFrame:
    start = pd.Timestamp(start).normalize() if start is not None else pd.Timestamp.today().normalize()
    u = df[df["hp"].isna() & (df["date"] >= start) & (df["date"] < start + pd.Timedelta(days=days))]
    return u.copy()


def add_rest(df: pd.DataFrame) -> pd.DataFrame:
    """Días de descanso de cada equipo antes de cada juego (con el calendario completo)."""
    df = df.sort_values("date", kind="stable").reset_index(drop=True)
    long = pd.concat([
        pd.DataFrame({"i": df.index, "team": df["home"], "date": df["date"], "side": "h"}),
        pd.DataFrame({"i": df.index, "team": df["away"], "date": df["date"], "side": "a"}),
    ]).sort_values(["team", "date", "i"])
    long["rest"] = long.groupby("team")["date"].diff().dt.days
    r = long.pivot(index="i", columns="side", values="rest")
    df["home_rest"] = r["h"].reindex(df.index)
    df["away_rest"] = r["a"].reindex(df.index)
    return df


def norm_txt(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return " ".join(s.lower().replace(".", " ").split())


def match_team(query: str, sport: str, available) -> str:
    """Abreviatura del equipo a partir de nombre, apodo, ciudad o alias en español."""
    from teams import aliases
    available = sorted(set(available))
    al = aliases(sport, available)
    q = norm_txt(query)
    for abbr in available:
        if q == abbr.lower():
            return abbr
    exact = [a for a, names in al.items() if q in (norm_txt(n) for n in names)]
    if len(exact) == 1:
        return exact[0]
    sub = [a for a, names in al.items() if any(q in norm_txt(n) for n in names)]
    if len(sub) == 1:
        return sub[0]
    if len(sub) > 1:
        sys.exit(f"'{query}' es ambiguo: " + ", ".join(f"{a} ({al[a][0]})" for a in sub))
    flat = {norm_txt(n): a for a, names in al.items() for n in names}
    best = difflib.get_close_matches(q, list(flat), n=1, cutoff=0.6)
    if best:
        return flat[best[0]]
    sys.exit(f"Equipo '{query}' no encontrado. Disponibles:\n  " +
             "\n  ".join(f"{a}: {al[a][0]}" for a in available))


def team_label(abbr: str, sport: str) -> str:
    from teams import aliases
    return aliases(sport, [abbr]).get(abbr, [abbr])[0]


# ------------------------------ cuotas ------------------------------------ #
def american_to_decimal(o: float) -> float:
    return 1 + (o / 100 if o > 0 else 100 / -o)


def no_vig(ml_home: float, ml_away: float):
    if any(pd.isna(v) or v == 0 for v in (ml_home, ml_away)):
        return None
    ih, ia = 1 / american_to_decimal(ml_home), 1 / american_to_decimal(ml_away)
    return ih / (ih + ia)
