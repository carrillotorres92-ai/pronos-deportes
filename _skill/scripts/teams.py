"""Nombres y alias (inglés y español) de los equipos. El primer nombre es el oficial."""

NBA = {
    "ATL": ["Atlanta Hawks", "Hawks", "Halcones"], "BOS": ["Boston Celtics", "Celtics"],
    "BKN": ["Brooklyn Nets", "Nets"], "CHA": ["Charlotte Hornets", "Hornets", "Avispones"],
    "CHI": ["Chicago Bulls", "Bulls", "Toros"], "CLE": ["Cleveland Cavaliers", "Cavaliers", "Cavs"],
    "DAL": ["Dallas Mavericks", "Mavericks", "Mavs"], "DEN": ["Denver Nuggets", "Nuggets"],
    "DET": ["Detroit Pistons", "Pistons"], "GS": ["Golden State Warriors", "Warriors", "GSW", "Guerreros"],
    "HOU": ["Houston Rockets", "Rockets"], "IND": ["Indiana Pacers", "Pacers"],
    "LAC": ["LA Clippers", "Los Angeles Clippers", "Clippers"],
    "LAL": ["Los Angeles Lakers", "Lakers"], "MEM": ["Memphis Grizzlies", "Grizzlies"],
    "MIA": ["Miami Heat", "Heat"], "MIL": ["Milwaukee Bucks", "Bucks"],
    "MIN": ["Minnesota Timberwolves", "Timberwolves", "Wolves"],
    "NO": ["New Orleans Pelicans", "Pelicans", "NOP"], "NY": ["New York Knicks", "Knicks", "NYK"],
    "OKC": ["Oklahoma City Thunder", "Thunder"], "ORL": ["Orlando Magic", "Magic"],
    "PHI": ["Philadelphia 76ers", "76ers", "Sixers"], "PHX": ["Phoenix Suns", "Suns", "Soles"],
    "POR": ["Portland Trail Blazers", "Trail Blazers", "Blazers"],
    "SAC": ["Sacramento Kings", "Kings", "Reyes"], "SA": ["San Antonio Spurs", "Spurs", "SAS"],
    "TOR": ["Toronto Raptors", "Raptors"], "UTAH": ["Utah Jazz", "Jazz", "UTA"],
    "WSH": ["Washington Wizards", "Wizards", "WAS"],
}

NFL = {
    "ARI": ["Arizona Cardinals", "Cardinals", "Cardenales"], "ATL": ["Atlanta Falcons", "Falcons", "Halcones"],
    "BAL": ["Baltimore Ravens", "Ravens", "Cuervos"], "BUF": ["Buffalo Bills", "Bills", "Bufalos"],
    "CAR": ["Carolina Panthers", "Panthers", "Panteras"], "CHI": ["Chicago Bears", "Bears", "Osos"],
    "CIN": ["Cincinnati Bengals", "Bengals", "Bengalies"], "CLE": ["Cleveland Browns", "Browns", "Cafes"],
    "DAL": ["Dallas Cowboys", "Cowboys", "Vaqueros"], "DEN": ["Denver Broncos", "Broncos"],
    "DET": ["Detroit Lions", "Lions", "Leones"], "GB": ["Green Bay Packers", "Packers", "Empacadores"],
    "HOU": ["Houston Texans", "Texans", "Texanos"], "IND": ["Indianapolis Colts", "Colts", "Potros"],
    "JAX": ["Jacksonville Jaguars", "Jaguars", "Jaguares"], "KC": ["Kansas City Chiefs", "Chiefs", "Jefes"],
    "LA": ["Los Angeles Rams", "Rams", "Carneros", "LAR"],
    "LAC": ["Los Angeles Chargers", "Chargers", "Cargadores"],
    "LV": ["Las Vegas Raiders", "Raiders", "Malosos", "Incursores"],
    "MIA": ["Miami Dolphins", "Dolphins", "Delfines"], "MIN": ["Minnesota Vikings", "Vikings", "Vikingos"],
    "NE": ["New England Patriots", "Patriots", "Patriotas"], "NO": ["New Orleans Saints", "Saints", "Santos"],
    "NYG": ["New York Giants", "Giants", "Gigantes"], "NYJ": ["New York Jets", "Jets"],
    "PHI": ["Philadelphia Eagles", "Eagles", "Aguilas"], "PIT": ["Pittsburgh Steelers", "Steelers", "Acereros"],
    "SEA": ["Seattle Seahawks", "Seahawks", "Halcones Marinos"],
    "SF": ["San Francisco 49ers", "49ers", "Niners", "49s"],
    "TB": ["Tampa Bay Buccaneers", "Buccaneers", "Bucs", "Bucaneros"],
    "TEN": ["Tennessee Titans", "Titans", "Titanes"],
    "WAS": ["Washington Commanders", "Commanders", "Comandantes"],
}

MLB = {
    "AZ": ["Arizona Diamondbacks", "Diamondbacks", "D-backs", "Dbacks", "ARI", "Cascabeles"],
    "ATH": ["Athletics", "A's", "Atleticos", "OAK", "Oakland"],
    "ATL": ["Atlanta Braves", "Braves", "Bravos"], "BAL": ["Baltimore Orioles", "Orioles", "Orioles"],
    "BOS": ["Boston Red Sox", "Red Sox", "Medias Rojas"], "CHC": ["Chicago Cubs", "Cubs", "Cachorros"],
    "CWS": ["Chicago White Sox", "White Sox", "Medias Blancas", "CHW"], "CIN": ["Cincinnati Reds", "Reds", "Rojos"],
    "CLE": ["Cleveland Guardians", "Guardians", "Guardianes"], "COL": ["Colorado Rockies", "Rockies", "Rocosos"],
    "DET": ["Detroit Tigers", "Tigers", "Tigres"], "HOU": ["Houston Astros", "Astros"],
    "KC": ["Kansas City Royals", "Royals", "Reales", "KCR"],
    "LAA": ["Los Angeles Angels", "Angels", "Angelinos", "Anaheim"],
    "LAD": ["Los Angeles Dodgers", "Dodgers"], "MIA": ["Miami Marlins", "Marlins", "Marlines"],
    "MIL": ["Milwaukee Brewers", "Brewers", "Cerveceros"], "MIN": ["Minnesota Twins", "Twins", "Mellizos"],
    "NYM": ["New York Mets", "Mets"], "NYY": ["New York Yankees", "Yankees", "Yanquis"],
    "PHI": ["Philadelphia Phillies", "Phillies", "Filis"], "PIT": ["Pittsburgh Pirates", "Pirates", "Piratas"],
    "SD": ["San Diego Padres", "Padres", "SDP"], "SF": ["San Francisco Giants", "Giants", "Gigantes", "SFG"],
    "SEA": ["Seattle Mariners", "Mariners", "Marineros"], "STL": ["St. Louis Cardinals", "Cardinals", "Cardenales"],
    "TB": ["Tampa Bay Rays", "Rays", "TBR"], "TEX": ["Texas Rangers", "Rangers", "Vigilantes"],
    "TOR": ["Toronto Blue Jays", "Blue Jays", "Azulejos"], "WSH": ["Washington Nationals", "Nationals", "Nacionales", "WSN"],
}

# Liga Mexicana del Pacífico (abreviaturas de la MLB Stats API)
LMP = {
    "CUL": ["Tomateros de Culiacán", "Tomateros", "Culiacan"],
    "GSV": ["Algodoneros de Guasave", "Algodoneros", "Guasave"],
    "HER": ["Naranjeros de Hermosillo", "Naranjeros", "Hermosillo"],
    "JAL": ["Charros de Jalisco", "Charros", "Jalisco", "Guadalajara"],
    "MAZ": ["Venados de Mazatlán", "Venados", "Mazatlan"],
    "MOC": ["Cañeros de Los Mochis", "Cañeros", "Caneros", "Los Mochis", "Mochis"],
    "MTY": ["Sultanes de Monterrey", "Sultanes", "Monterrey"],
    "MXC": ["Águilas de Mexicali", "Aguilas", "Mexicali"],
    "NAV": ["Mayos de Navojoa", "Mayos", "Navojoa"],
    "NAY": ["Jaguares de Nayarit", "Jaguares", "Nayarit", "Tepic"],
    "OBR": ["Yaquis de Obregón", "Yaquis", "Obregon", "Ciudad Obregon"],
    "TBT": ["Tucson", "Tucson Baseball Team"],
}

# Liga Mexicana de Beisbol (abreviaturas de la MLB Stats API; Saltillo cambió de SLT a SLW en 2026)
LMB = {
    "AGS": ["Rieleros de Aguascalientes", "Rieleros", "Aguascalientes"],
    "CAM": ["Piratas de Campeche", "Piratas", "Campeche"],
    "CHI": ["Dorados de Chihuahua", "Dorados", "Chihuahua"],
    "DUR": ["Caliente de Durango", "Caliente", "Durango"],
    "JAL": ["Charros de Jalisco", "Charros", "Jalisco", "Guadalajara"],
    "LAG": ["Algodoneros Unión Laguna", "Algodoneros", "Union Laguna", "Torreon"],
    "LAR": ["Tecos de los Dos Laredos", "Tecos", "Dos Laredos", "Nuevo Laredo"],
    "LEO": ["Bravos de León", "Bravos", "Leon"],
    "MEX": ["Diablos Rojos del México", "Diablos Rojos", "Diablos", "Mexico"],
    "MTY": ["Sultanes de Monterrey", "Sultanes", "Monterrey"],
    "MVA": ["Acereros del Norte", "Acereros", "Monclova"],
    "OAX": ["Guerreros de Oaxaca", "Guerreros", "Oaxaca"],
    "PUE": ["Pericos de Puebla", "Pericos", "Puebla"],
    "QRO": ["Conspiradores de Querétaro", "Conspiradores", "Queretaro"],
    "SLT": ["Saraperos de Saltillo", "Saraperos", "Saltillo", "SLW"],
    "TAB": ["Olmecas de Tabasco", "Olmecas", "Tabasco", "Villahermosa"],
    "TIG": ["Tigres de Quintana Roo", "Tigres", "Quintana Roo", "Cancun"],
    "TIJ": ["Toros de Tijuana", "Toros", "Tijuana"],
    "VER": ["El Águila de Veracruz", "Aguila", "Veracruz"],
    "YUC": ["Leones de Yucatán", "Leones", "Yucatan", "Merida"],
}
LMB_FIX = {"SLW": "SLT"}
LMB_ZONA = {"Norte": ["AGS", "CHI", "DUR", "JAL", "LAG", "LAR", "MTY", "MVA", "SLT", "TIJ"],
            "Sur": ["CAM", "LEO", "MEX", "OAX", "PUE", "QRO", "TAB", "TIG", "VER", "YUC"]}

# Códigos de Retrosheet -> abreviaturas MLB actuales
RETRO_MLB = {"ANA": "LAA", "ARI": "AZ", "CHA": "CWS", "CHN": "CHC", "KCA": "KC", "LAN": "LAD",
             "NYA": "NYY", "NYN": "NYM", "OAK": "ATH", "SDN": "SD", "SFN": "SF", "SLN": "STL",
             "TBA": "TB", "WAS": "WSH", "FLO": "MIA"}
# Reubicaciones NFL (nflverse conserva el código histórico)
NFL_RELOC = {"OAK": "LV", "SD": "LAC", "STL": "LA", "LAR": "LA"}
MLB_API_FIX = {"OAK": "ATH", "ARI": "AZ", "CHW": "CWS", "WSN": "WSH", "KCR": "KC", "SDP": "SD",
               "SFG": "SF", "TBR": "TB"}

TABLES = {"nba": NBA, "nfl": NFL, "mlb": MLB, "lmp": LMP, "lmb": LMB}


_NCAA = {}


CSV_TABLES = ("ncaam", "ncaaw", "nhl")


def ncaa_table(sport: str) -> dict:
    """NCAA y NHL: nombres desde <SPORT>_equipos.csv (lo escribe fetch_data.py)."""
    s = sport.lower()
    if s not in _NCAA:
        import pandas as pd
        from common import DATA_DIR
        try:
            e = pd.read_csv(DATA_DIR / f"{s.upper()}_equipos.csv", dtype=str)
            _NCAA[s] = {r.abr: [r.nombre, r.completo, r.abr] for r in e.itertuples()}
        except Exception:  # noqa: BLE001
            _NCAA[s] = {}
    return _NCAA[s]


def tabla(sport: str) -> dict:
    """{abreviatura: [nombre oficial, alias...]} de cualquier deporte."""
    return ncaa_table(sport) if sport.lower() in CSV_TABLES else TABLES[sport.lower()]


def aliases(sport: str, available) -> dict:
    t = tabla(sport)
    return {a: t.get(a, [a]) for a in available}
