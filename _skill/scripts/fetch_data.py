#!/usr/bin/env python3
"""Descarga resultados y calendario (incluye juegos futuros) de NBA, NFL, MLB y basquetbol
universitario (NCAA División I, masculino y femenino).

Fuentes gratuitas, sin registro:
  NFL  nflverse (GitHub): resultados desde 1999, líneas de cierre (spread, total, moneyline)
  NBA  sportsdataverse/hoopR (GitHub, parquet) con respaldo en la API pública de ESPN
  NCAA sportsdataverse hoopR-mbb / wehoop-wbb (GitHub, parquet) + conferencias de ESPN
  NHL  API oficial de estadísticas de la NHL (api.nhle.com)
  MLB  Retrosheet (temporadas cerradas, con abridores) + MLB Stats API (temporada en curso,
       próximos juegos y lanzadores probables)
  LMP  MLB Stats API, ligas invernales (sportId 17, liga 132): resultados y calendario
  LMB  MLB Stats API, ligas independientes (sportId 23, liga 125): resultados y calendario

Ejemplos:
    python scripts/fetch_data.py --sport nfl --seasons 4
    python scripts/fetch_data.py --sport nba mlb --seasons 3
    python scripts/fetch_data.py --sport nfl --file games.csv     # CSV local de nflverse
Se guarda en ./deportes_data/<DEPORTE>.csv (cambia con DEPORTES_DATA_DIR).
"""
import argparse
import io
import json
import sys
import urllib.request
from datetime import date, timedelta

import numpy as np
import pandas as pd

from common import DATA_DIR, data_path, finalize, norm_txt, played
from teams import LMB_FIX, MLB_API_FIX, NFL_RELOC, RETRO_MLB

UA = {"User-Agent": "Mozilla/5.0 (deportes-predictor)"}


def get(url: str, timeout: int = 60) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def get_json(url: str):
    return json.loads(get(url).decode("utf-8"))


# --------------------------------- NFL ------------------------------------ #
NFL_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"


def fetch_nfl(n: int, file: str | None = None) -> pd.DataFrame:
    raw = pd.read_csv(file) if file else pd.read_csv(io.BytesIO(get(NFL_URL)))
    seasons = sorted(raw["season"].unique())
    last_played = raw.loc[raw["home_score"].notna(), "season"].max()
    keep = [s for s in seasons if s <= max(last_played, raw["season"].max())][-n:]
    g = raw[raw["season"].isin(keep)].copy()
    fix = lambda s: s.replace(NFL_RELOC)
    return finalize(pd.DataFrame({
        "date": g["gameday"], "season": g["season"],
        "stype": np.where(g["game_type"] == "REG", "reg", "post"),
        "home": fix(g["home_team"]), "away": fix(g["away_team"]),
        "hp": g["home_score"], "ap": g["away_score"],
        "neutral": g["location"].eq("Neutral"),
        # nflverse: spread_line > 0 = local favorito. Convención de apuestas: local -X
        "spread": -g["spread_line"], "total_line": g["total_line"],
        "ml_home": g["home_moneyline"], "ml_away": g["away_moneyline"],
    }))


# --------------------------------- NBA ------------------------------------ #
HOOPR = ("https://raw.githubusercontent.com/sportsdataverse/hoopR-nba-data/main/"
         "nba/schedules/parquet/nba_schedule_{y}.parquet")
NBA_TEAMS = {"ATL", "BOS", "BKN", "CHA", "CHI", "CLE", "DAL", "DEN", "DET", "GS", "HOU", "IND",
             "LAC", "LAL", "MEM", "MIA", "MIL", "MIN", "NO", "NY", "OKC", "ORL", "PHI", "PHX",
             "POR", "SAC", "SA", "TOR", "UTAH", "WSH"}


def nba_season_label(d: date) -> int:
    """Temporada NBA por año de cierre (2026-27 -> 2027)."""
    return d.year + 1 if d.month >= 8 else d.year


def fetch_nba_hoopr(n: int) -> pd.DataFrame:
    cur = nba_season_label(date.today())
    frames = []
    for y in range(cur - n + 1, cur + 1):
        try:
            frames.append(pd.read_parquet(io.BytesIO(get(HOOPR.format(y=y)))))
            print(f"  temporada {y - 1}-{str(y)[2:]}: ok")
        except Exception as e:
            print(f"  temporada {y}: sin datos ({e})", file=sys.stderr)
    if not frames:
        raise RuntimeError("hoopR no disponible")
    d = pd.concat(frames, ignore_index=True)
    d = d[d["season_type"].isin([2, 3, 5])]
    d = d[d["home_abbreviation"].isin(NBA_TEAMS) & d["away_abbreviation"].isin(NBA_TEAMS)]
    done = d["status_type_completed"].astype(bool)
    return finalize(pd.DataFrame({
        "date": pd.to_datetime(d["game_date"]), "season": d["season"],
        "stype": np.where(d["season_type"] == 2, "reg", "post"),
        "home": d["home_abbreviation"], "away": d["away_abbreviation"],
        "hp": d["home_score"].where(done), "ap": d["away_score"].where(done),
        "neutral": d["neutral_site"].fillna(False).astype(bool),
    }).drop_duplicates(subset=["date", "home", "away"]))


ESPN = "https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard?dates={d}&limit=200"


def espn_day(path: str, d: date) -> list[dict]:
    js = get_json(ESPN.format(path=path, d=d.strftime("%Y%m%d")))
    rows = []
    for ev in js.get("events", []):
        c = ev["competitions"][0]
        t = {x["homeAway"]: x for x in c["competitors"]}
        done = ev["status"]["type"].get("completed", False)
        st = ev.get("season", {}).get("type", 2)
        if st not in (2, 3, 5):
            continue
        odds = (c.get("odds") or [{}])[0]
        rows.append({
            "date": d, "season": ev.get("season", {}).get("year"),
            "stype": "reg" if st == 2 else "post",
            "home": t["home"]["team"]["abbreviation"], "away": t["away"]["team"]["abbreviation"],
            "hp": float(t["home"]["score"]) if done else np.nan,
            "ap": float(t["away"]["score"]) if done else np.nan,
            "neutral": c.get("neutralSite", False),
            "total_line": odds.get("overUnder"),
        })
    return rows


def fetch_nba_espn(n: int) -> pd.DataFrame:
    """Respaldo: un request por día (lento, ~2-4 min por temporada)."""
    today = date.today()
    start = date(today.year - n + (1 if today.month >= 8 else 0), 10, 1)
    rows, d = [], start
    while d <= today + timedelta(days=10):
        if not (7 <= d.month <= 9):
            try:
                rows += espn_day("basketball/nba", d)
            except Exception as e:
                print(f"  {d}: {e}", file=sys.stderr)
        d += timedelta(days=1)
    df = pd.DataFrame(rows)
    df = df[df["home"].isin(NBA_TEAMS) & df["away"].isin(NBA_TEAMS)]
    return finalize(df)


def fetch_nba(n: int, file: str | None = None) -> pd.DataFrame:
    if file:
        return finalize(pd.read_csv(file))
    try:
        return fetch_nba_hoopr(n)
    except Exception as e:
        print(f"  hoopR falló ({e}); uso la API de ESPN (más lento)…", file=sys.stderr)
        return fetch_nba_espn(n)


# --------------------------------- MLB ------------------------------------ #
RETRO = "https://raw.githubusercontent.com/chadwickbureau/retrosheet/master/seasons/{y}/{f}"
MLB_API = ("https://statsapi.mlb.com/api/v1/schedule?sportId=1&startDate={a}&endDate={b}"
           "&gameType=R,F,D,L,W&hydrate=probablePitcher,team")


def fetch_retrosheet(y: int) -> pd.DataFrame | None:
    for f in (f"GL{y}.TXT", f"gl{y}.txt", f"GL{y}.txt"):
        try:
            raw = get(RETRO.format(y=y, f=f))
            break
        except Exception:
            continue
    else:
        return None
    g = pd.read_csv(io.BytesIO(raw), header=None, dtype=str, encoding="latin-1")
    m = lambda s: s.replace(RETRO_MLB)
    return pd.DataFrame({
        "date": pd.to_datetime(g[0], format="%Y%m%d"), "season": y, "stype": "reg",
        "away": m(g[3]), "home": m(g[6]),
        "ap": pd.to_numeric(g[9]), "hp": pd.to_numeric(g[10]),
        "neutral": False,
        "away_sp": g[102].map(norm_txt), "home_sp": g[104].map(norm_txt),
    })


def fetch_mlb_api(a: date, b: date) -> pd.DataFrame:
    js = get_json(MLB_API.format(a=a.isoformat(), b=b.isoformat()))
    rows = []
    for day in js.get("dates", []):
        for gm in day.get("games", []):
            t = gm["teams"]
            state = gm.get("status", {}).get("detailedState", "")
            if state in ("Postponed", "Cancelled", "Suspended"):
                continue
            fin = gm.get("status", {}).get("abstractGameState") == "Final"
            ab = lambda side: MLB_API_FIX.get(t[side]["team"].get("abbreviation", ""),
                                              t[side]["team"].get("abbreviation", ""))
            sp = lambda side: norm_txt(t[side].get("probablePitcher", {}).get("fullName", "")) or None
            rows.append({
                "date": pd.Timestamp(gm["officialDate"]), "season": int(gm.get("season", a.year)),
                "stype": "reg" if gm.get("gameType") == "R" else "post",
                "home": ab("home"), "away": ab("away"),
                "hp": t["home"].get("score") if fin else np.nan,
                "ap": t["away"].get("score") if fin else np.nan,
                "neutral": False, "home_sp": sp("home"), "away_sp": sp("away"),
            })
    return pd.DataFrame(rows)


def fetch_mlb(n: int, file: str | None = None) -> pd.DataFrame:
    if file:
        return finalize(pd.read_csv(file))
    today = date.today()
    cur = today.year if today.month >= 3 else today.year - 1
    frames = []
    for y in range(cur - n + 1, cur + 1):
        rs = fetch_retrosheet(y)
        if rs is not None and len(rs) > 2000:
            frames.append(rs)
            print(f"  {y}: Retrosheet ({len(rs)} juegos)")
            try:  # postemporada desde la API oficial
                po = fetch_mlb_api(date(y, 9, 28), date(y, 11, 10))
                po = po[po["stype"] == "post"]
                if len(po):
                    frames.append(po)
                    print(f"  {y}: postemporada MLB API ({len(po)} juegos)")
            except Exception:
                pass
            continue
        try:
            api = fetch_mlb_api(date(y, 3, 1), min(date(y, 11, 15), today + timedelta(days=10)))
            frames.append(api)
            print(f"  {y}: MLB Stats API ({api['hp'].notna().sum()} jugados)")
        except Exception as e:
            print(f"  {y}: sin datos ({e})", file=sys.stderr)
    if not frames:
        raise RuntimeError("No se pudo descargar MLB")
    df = pd.concat(frames, ignore_index=True)
    return finalize(df)


# ------------------------------ NCAA (D-I) --------------------------------- #
NCAA = {
    "ncaam": dict(path="mens-college-basketball",
                  url="https://raw.githubusercontent.com/sportsdataverse/hoopR-mbb-data/main/"
                      "mbb/schedules/parquet/mbb_schedule_{y}.parquet"),
    "ncaaw": dict(path="womens-college-basketball",
                  url="https://raw.githubusercontent.com/sportsdataverse/wehoop-wbb-data/main/"
                      "wbb/schedules/parquet/wbb_schedule_{y}.parquet"),
}


def ncaa_d1(sport: str, season: int) -> pd.DataFrame:
    """Conferencia de cada equipo de la División I (API core de ESPN): id de equipo -> conferencia."""
    base = (f"https://sports.core.api.espn.com/v2/sports/basketball/leagues/{NCAA[sport]['path']}"
            f"/seasons/{season}/types/2/groups")
    rows = []
    for it in get_json(f"{base}/50/children?limit=100")["items"]:
        g = get_json(it["$ref"])
        tm = get_json(g["teams"]["$ref"].split("?")[0] + "?limit=100")
        for x in tm.get("items", []):
            rows.append(dict(id=x["$ref"].split("/teams/")[1].split("?")[0], conferencia=g.get("shortName") or g["name"],
                             conferencia_larga=g["name"]))
    return pd.DataFrame(rows).drop_duplicates("id")


def fetch_ncaa(sport: str, n: int, file: str | None = None) -> pd.DataFrame:
    if file:
        return finalize(pd.read_csv(file))
    cur = nba_season_label(date.today())
    conf = ncaa_d1(sport, cur)
    frames = []
    for y in range(cur - n + 1, cur + 1):
        try:
            frames.append(pd.read_parquet(io.BytesIO(get(NCAA[sport]["url"].format(y=y), timeout=120))))
            print(f"  temporada {y - 1}-{str(y)[2:]}: ok")
        except Exception as e:
            print(f"  temporada {y}: sin datos ({e})", file=sys.stderr)
    if not frames:
        raise RuntimeError("hoopR/wehoop no disponible")
    d = pd.concat(frames, ignore_index=True)
    d = d[d["season_type"].isin([2, 3])]
    # nombres y escudos desde el propio calendario (lo más reciente manda)
    cols = ["id", "abbreviation", "location", "display_name", "logo"]
    eq = pd.concat([d[[f"{s}_{c}" for c in cols]].set_axis(cols, axis=1).assign(f=d["date"]) for s in ("home", "away")])
    eq = eq.assign(id=eq["id"].astype(str)).sort_values("f").drop_duplicates("id", keep="last")
    eq = eq.merge(conf, on="id", how="inner")                    # solo División I
    eq = eq.rename(columns={"abbreviation": "abr", "location": "nombre", "display_name": "completo"})
    dup = eq["abr"].duplicated(keep=False)                       # abreviaturas repetidas: se usa el id
    eq.loc[dup, "abr"] = eq.loc[dup, "abr"] + "-" + eq.loc[dup, "id"]
    eq[["id", "abr", "nombre", "completo", "conferencia", "conferencia_larga", "logo"]].to_csv(
        DATA_DIR / f"{sport.upper()}_equipos.csv", index=False)
    ab = dict(zip(eq["id"], eq["abr"]))
    h, a = d["home_id"].astype(str).map(ab), d["away_id"].astype(str).map(ab)
    ok = h.notna() & a.notna()                       # solo juegos entre equipos de la División I
    d, h, a = d[ok], h[ok], a[ok]
    done = d["status_type_completed"].astype(bool)
    return finalize(pd.DataFrame({
        "date": pd.to_datetime(d["date"], utc=True).dt.tz_convert("America/New_York").dt.tz_localize(None),
        "season": d["season"], "stype": np.where(d["season_type"] == 2, "reg", "post"),
        "home": h, "away": a,
        "hp": d["home_score"].where(done), "ap": d["away_score"].where(done),
        "neutral": d["neutral_site"].fillna(False).astype(bool),
    }).drop_duplicates(subset=["date", "home", "away"]))


# --------------------------------- NHL ------------------------------------ #
NHL_GAMES = "https://api.nhle.com/stats/rest/en/game?cayenneExp=season={s}"
NHL_TEAMS = "https://api.nhle.com/stats/rest/en/team"


def fetch_nhl(n: int, file: str | None = None) -> pd.DataFrame:
    """API oficial de estadísticas de la NHL: un request por temporada, con juegos futuros.
    `ot` = 1 si se decidió en prórroga o penales (period > 3)."""
    if file:
        return finalize(pd.read_csv(file))
    teams = {t["id"]: t for t in get_json(NHL_TEAMS)["data"]}
    cur = nba_season_label(date.today())
    frames = []
    for y in range(cur - n + 1, cur + 1):
        try:
            d = pd.DataFrame(get_json(NHL_GAMES.format(s=f"{y - 1}{y}"))["data"])
            frames.append(d)
            print(f"  temporada {y - 1}-{str(y)[2:]}: {len(d)} juegos")
        except Exception as e:
            print(f"  temporada {y}: sin datos ({e})", file=sys.stderr)
    if not frames:
        print("  API de la NHL no disponible: uso el archivo guardado + ESPN", file=sys.stderr)
        return fetch_nhl_espn()
    d = pd.concat(frames, ignore_index=True)
    d = d[d["gameType"].isin([2, 3])]
    done = d["gameStateId"].isin([6, 7])
    ab = lambda s: s.map(lambda i: teams.get(i, {}).get("triCode"))
    df = pd.DataFrame({
        "date": pd.to_datetime(d["gameDate"]), "season": d["season"].astype(str).str[4:].astype(int),
        "stype": np.where(d["gameType"] == 2, "reg", "post"),
        "home": ab(d["homeTeamId"]), "away": ab(d["visitingTeamId"]),
        "hp": d["homeScore"].where(done), "ap": d["visitingScore"].where(done),
        "neutral": False, "ot": np.where(done, (d["period"] > 3).astype(float), np.nan),
    }).dropna(subset=["home", "away"])
    usados = set(df["home"]) | set(df["away"])
    eq = pd.DataFrame([dict(id=t["id"], abr=t["triCode"], nombre=t["fullName"], completo=t["fullName"])
                       for t in teams.values() if t["triCode"] in usados]).drop_duplicates("abr", keep="last")
    eq.to_csv(DATA_DIR / "NHL_equipos.csv", index=False)
    return finalize(df.drop_duplicates(subset=["date", "home", "away"]))


# 4-dic-2026: api.nhle.com/stats/rest/en/game responde "Invalid filter" a cualquier consulta y api-web.nhle.com
# no está permitido en la red del entorno. Respaldo: el NHL.csv guardado (trae el calendario de toda la temporada)
# y el scoreboard de ESPN para los marcadores recientes y los próximos días.
ESPN_NHL_FIX = {"NJ": "NJD", "SJ": "SJS", "LA": "LAK", "TB": "TBL", "UTAH": "UTA"}


def fetch_nhl_espn(atras: int = 5, adelante: int = 14) -> pd.DataFrame:
    p = data_path("nhl")
    if not p.exists():
        raise RuntimeError("API de la NHL no disponible y no hay NHL.csv guardado")
    base = pd.read_csv(p)
    base["date"] = pd.to_datetime(base["date"])
    jugados = base[base["hp"].notna()]
    desde = (jugados["date"].max().date() if len(jugados) else date.today()) - timedelta(days=atras)
    rows, d = [], desde
    while d <= date.today() + timedelta(days=adelante):
        try:
            js = get_json(ESPN.format(path="hockey/nhl", d=d.strftime("%Y%m%d")))
        except Exception as e:
            print(f"  ESPN NHL {d}: {e}", file=sys.stderr)
            d += timedelta(days=1)
            continue
        for ev in js.get("events", []):
            st = ev.get("season", {}).get("type", 2)
            if st not in (2, 3):
                continue
            c = ev["competitions"][0]
            t = {x["homeAway"]: x for x in c["competitors"]}
            done = ev["status"]["type"].get("completed", False)
            ab = lambda x: ESPN_NHL_FIX.get(x["team"]["abbreviation"], x["team"]["abbreviation"])
            rows.append({"date": pd.Timestamp(d), "season": ev.get("season", {}).get("year"),
                         "stype": "reg" if st == 2 else "post", "home": ab(t["home"]), "away": ab(t["away"]),
                         "hp": float(t["home"]["score"]) if done else np.nan,
                         "ap": float(t["away"]["score"]) if done else np.nan, "neutral": False,
                         "ot": float(ev["status"].get("period", 3) > 3) if done else np.nan})
        d += timedelta(days=1)
    nuevos = pd.DataFrame(rows)
    print(f"  ESPN: {len(nuevos)} juegos del {desde} al {date.today() + timedelta(days=adelante)} "
          f"({int(nuevos['hp'].notna().sum()) if len(nuevos) else 0} con marcador)")
    if len(nuevos):
        desconocidos = (set(nuevos["home"]) | set(nuevos["away"])) - (set(base["home"]) | set(base["away"]))
        if desconocidos:
            print(f"  aviso: abreviaturas de ESPN sin equivalencia: {sorted(desconocidos)}", file=sys.stderr)
        clave = lambda x: x["date"].dt.strftime("%Y-%m-%d") + "|" + x["home"] + "|" + x["away"]
        nuevos.index = clave(nuevos)
        base.index = clave(base)
        comunes = base.index.intersection(nuevos.index)
        for col in ("hp", "ap", "ot", "stype"):
            base.loc[comunes, col] = nuevos.loc[comunes, col].where(nuevos.loc[comunes, col].notna(), base.loc[comunes, col])
        # juegos reprogramados o que no estaban en el calendario guardado
        extra = nuevos.loc[nuevos.index.difference(base.index)]
        base = pd.concat([base, extra], ignore_index=True)
    return finalize(base.reset_index(drop=True).drop_duplicates(subset=["date", "home", "away"], keep="last"))


# --------------------------- LMP (Liga Mexicana del Pacífico) --------------------------- #
LMP_API = ("https://statsapi.mlb.com/api/v1/schedule?sportId=17&leagueId=132&startDate={a}&endDate={b}"
           "&gameType=R,F,D,L,W&hydrate=team")


def fetch_lmp(n: int, file: str | None = None) -> pd.DataFrame:
    """Temporada invernal de octubre a enero: se guarda por año de cierre (2027 = 2026-27).
    Los dobles juegos (mismo día y mismos equipos) se conservan: son dos juegos reales."""
    if file:
        return finalize(pd.read_csv(file))
    today = date.today()
    cur = today.year + 1 if today.month >= 8 else today.year
    rows = []
    for y in range(cur - n + 1, cur + 1):
        try:
            js = get_json(LMP_API.format(a=f"{y - 1}-09-15", b=f"{y}-02-15"))
        except Exception as e:
            print(f"  temporada {y - 1}-{str(y)[2:]}: sin datos ({e})", file=sys.stderr)
            continue
        k = 0
        for day in js.get("dates", []):
            for gm in day.get("games", []):
                st = gm.get("status", {})
                if st.get("detailedState") in ("Postponed", "Cancelled", "Suspended") or \
                        st.get("codedGameState") in ("C", "D"):
                    continue
                t = gm["teams"]
                fin = st.get("abstractGameState") == "Final" and t["home"].get("score") is not None
                rows.append({
                    "date": pd.Timestamp(gm["officialDate"]), "season": y,
                    "stype": "reg" if gm.get("gameType") == "R" else "post",
                    "home": t["home"]["team"].get("abbreviation"), "away": t["away"]["team"].get("abbreviation"),
                    "hp": t["home"].get("score") if fin else np.nan,
                    "ap": t["away"].get("score") if fin else np.nan,
                    "neutral": False,
                })
                k += 1
        print(f"  temporada {y - 1}-{str(y)[2:]}: {k} juegos")
    if not rows:
        raise RuntimeError("MLB Stats API (LMP) no disponible")
    df = pd.DataFrame(rows).dropna(subset=["home", "away"])
    return finalize(df)


# --------------------------- LMB (Liga Mexicana de Beisbol) --------------------------- #
LMB_API = ("https://statsapi.mlb.com/api/v1/schedule?sportId=23&leagueId=125&startDate={a}&endDate={b}"
           "&gameType=R,F,D,L,W&hydrate=team")


def fetch_lmb(n: int, file: str | None = None) -> pd.DataFrame:
    """Temporada de verano (abril a septiembre), por año natural como la MLB. Los dobles juegos
    se conservan: son dos juegos reales."""
    if file:
        return finalize(pd.read_csv(file))
    today = date.today()
    cur = today.year if today.month >= 3 else today.year - 1
    rows = []
    for y in range(cur - n + 1, cur + 1):
        try:
            js = get_json(LMB_API.format(a=f"{y}-03-01", b=f"{y}-10-31"))
        except Exception as e:
            print(f"  {y}: sin datos ({e})", file=sys.stderr)
            continue
        k = 0
        for day in js.get("dates", []):
            for gm in day.get("games", []):
                st = gm.get("status", {})
                if st.get("detailedState") in ("Postponed", "Cancelled", "Suspended") or \
                        st.get("codedGameState") in ("C", "D"):
                    continue
                t = gm["teams"]
                ab = lambda side: LMB_FIX.get(t[side]["team"].get("abbreviation"), t[side]["team"].get("abbreviation"))
                fin = st.get("abstractGameState") == "Final" and t["home"].get("score") is not None
                rows.append({
                    "date": pd.Timestamp(gm["officialDate"]), "season": y,
                    "stype": "reg" if gm.get("gameType") == "R" else "post",
                    "home": ab("home"), "away": ab("away"),
                    "hp": t["home"].get("score") if fin else np.nan,
                    "ap": t["away"].get("score") if fin else np.nan,
                    "neutral": False,
                })
                k += 1
        print(f"  {y}: {k} juegos")
    if not rows:
        raise RuntimeError("MLB Stats API (LMB) no disponible")
    return finalize(pd.DataFrame(rows).dropna(subset=["home", "away"]))


FETCHERS = {"nfl": fetch_nfl, "nba": fetch_nba, "mlb": fetch_mlb, "nhl": fetch_nhl, "lmp": fetch_lmp, "lmb": fetch_lmb,
            "ncaam": lambda n, f=None: fetch_ncaa("ncaam", n, f),
            "ncaaw": lambda n, f=None: fetch_ncaa("ncaaw", n, f)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sport", nargs="+", required=True, choices=list(FETCHERS))
    ap.add_argument("--seasons", type=int, default=3, help="Temporadas (def. 3; NFL recomendado 4)")
    ap.add_argument("--file", help="Importar archivo local en lugar de descargar")
    a = ap.parse_args()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for sp in a.sport:
        print(f"\n== {sp.upper()} ==")
        try:
            df = FETCHERS[sp](a.seasons, a.file)
        except Exception as e:
            print(f"ERROR: {e}", file=sys.stderr)
            continue
        df.to_csv(data_path(sp), index=False)
        p = played(df)
        fut = df["hp"].isna() & (df["date"] >= pd.Timestamp.today().normalize())
        print(f"  {len(p)} juegos jugados ({p['date'].min():%Y-%m-%d} a {p['date'].max():%Y-%m-%d}), "
              f"{fut.sum()} programados, {p['home'].nunique()} equipos")
        if p["spread"].notna().any():
            print(f"  con líneas de apuestas: {p['spread'].notna().mean():.0%}")
        if p["home_sp"].notna().any():
            print(f"  con abridores: {p['home_sp'].notna().mean():.0%}")
        print(f"  -> {data_path(sp)}")


if __name__ == "__main__":
    main()
