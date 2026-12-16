"""
Smart Team Name Normalizer & Cross-Source Alias Matcher
Bridges team names across CSV (Football-Data), ESPN API, and The Odds API.
"""

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Dict, Iterable, Optional

# Explicit canonical alias map: normalized_variant -> canonical CSV name
EXPLICIT_ALIASES: Dict[str, str] = {
    # England
    "manchester city": "Man City",
    "man city": "Man City",
    "manchester united": "Man United",
    "man united": "Man United",
    "man utd": "Man United",
    "tottenham hotspur": "Tottenham",
    "spurs": "Tottenham",
    "newcastle united": "Newcastle",
    "nottingham forest": "Nott'm Forest",
    "nottm forest": "Nott'm Forest",
    "brighton hove albion": "Brighton",
    "brighton and hove albion": "Brighton",
    "west ham united": "West Ham",
    "wolverhampton wanderers": "Wolves",
    "leeds united": "Leeds",
    "ipswich town": "Ipswich",
    "hull city": "Hull",
    "coventry city": "Coventry",
    "afc bournemouth": "Bournemouth",
    "leicester city": "Leicester",
    "sheffield united": "Sheffield United",
    "sheffield wednesday": "Sheffield Weds",
    "west bromwich albion": "West Brom",
    "blackburn rovers": "Blackburn",
    "norwich city": "Norwich",
    "stoke city": "Stoke",
    "swansea city": "Swansea",
    "cardiff city": "Cardiff",
    "preston north end": "Preston",
    "queens park rangers": "QPR",
    "derby county": "Derby",
    "oxford united": "Oxford",
    "plymouth argyle": "Plymouth",
    "luton town": "Luton",
    "bristol city": "Bristol City",
    # Spain
    "atletico madrid": "Ath Madrid",
    "atletico de madrid": "Ath Madrid",
    "athletic bilbao": "Ath Bilbao",
    "athletic club": "Ath Bilbao",
    "real betis": "Betis",
    "celta vigo": "Celta",
    "rc celta": "Celta",
    "real sociedad": "Sociedad",
    "rayo vallecano": "Vallecano",
    "deportivo alaves": "Alaves",
    "espanyol": "Espanol",
    "rcd espanyol": "Espanol",
    "deportivo la coruna": "La Coruna",
    "racing santander": "Santander",
    "real racing club": "Santander",
    "rcd mallorca": "Mallorca",
    "ca osasuna": "Osasuna",
    "getafe cf": "Getafe",
    "malaga cf": "Malaga",
    "elche cf": "Elche",
    "levante ud": "Levante",
    # Italy
    "ac milan": "Milan",
    "inter milan": "Inter",
    "internazionale": "Inter",
    "fc internazionale milano": "Inter",
    "as roma": "Roma",
    "ss lazio": "Lazio",
    "ssc napoli": "Napoli",
    "hellas verona": "Verona",
    "ac monza": "Monza",
    "como 1907": "Como",
    "us lecce": "Lecce",
    "parma calcio": "Parma",
    "parma calcio 1913": "Parma",
    "frosinone calcio": "Frosinone",
    "venezia fc": "Venezia",
    "genoa cfc": "Genoa",
    "cagliari calcio": "Cagliari",
    "torino fc": "Torino",
    "us sassuolo": "Sassuolo",
    # Germany
    "fc bayern munich": "Bayern Munich",
    "bayern munchen": "Bayern Munich",
    "fc bayern munchen": "Bayern Munich",
    "borussia dortmund": "Dortmund",
    "bayer leverkusen": "Leverkusen",
    "bayer 04 leverkusen": "Leverkusen",
    "eintracht frankfurt": "Ein Frankfurt",
    "borussia monchengladbach": "M'gladbach",
    "borussia mgladbach": "M'gladbach",
    "vfb stuttgart": "Stuttgart",
    "sc freiburg": "Freiburg",
    "tsg hoffenheim": "Hoffenheim",
    "tsg 1899 hoffenheim": "Hoffenheim",
    "1 fsv mainz 05": "Mainz",
    "fsv mainz 05": "Mainz",
    "mainz 05": "Mainz",
    "fc augsburg": "Augsburg",
    "sv werder bremen": "Werder Bremen",
    "1 fc union berlin": "Union Berlin",
    "fc union berlin": "Union Berlin",
    "1 fc koln": "FC Koln",
    "fc cologne": "FC Koln",
    "1 fc cologne": "FC Koln",
    "fc schalke 04": "Schalke 04",
    "schalke": "Schalke 04",
    "hamburger sv": "Hamburg",
    "sc paderborn 07": "Paderborn",
    "sc paderborn": "Paderborn",
    "sv elversberg": "Elversberg",
    "rb leipzig": "RB Leipzig",
    # France
    "paris saint germain": "Paris SG",
    "paris st germain": "Paris SG",
    "psg": "Paris SG",
    "olympique marseille": "Marseille",
    "olympique de marseille": "Marseille",
    "olympique lyonnais": "Lyon",
    "olympique lyon": "Lyon",
    "as monaco": "Monaco",
    "losc lille": "Lille",
    "ogc nice": "Nice",
    "rc lens": "Lens",
    "stade rennais": "Rennes",
    "stade brestois": "Brest",
    "stade brestois 29": "Brest",
    "rc strasbourg": "Strasbourg",
    "rc strasbourg alsace": "Strasbourg",
    "aj auxerre": "Auxerre",
    "angers sco": "Angers",
    "le havre ac": "Le Havre",
    "fc lorient": "Lorient",
    "toulouse fc": "Toulouse",
    "estac troyes": "Troyes",
    # Netherlands
    "psv": "PSV Eindhoven",
    "psv eindhoven": "PSV Eindhoven",
    "afc ajax": "Ajax",
    "ajax amsterdam": "Ajax",
    "feyenoord rotterdam": "Feyenoord",
    "az": "AZ Alkmaar",
    "az alkmaar": "AZ Alkmaar",
    "fc twente": "Twente",
    "fc utrecht": "Utrecht",
    "fc groningen": "Groningen",
    "sc heerenveen": "Heerenveen",
    "nec nijmegen": "Nijmegen",
    "nec": "Nijmegen",
    "fortuna sittard": "For Sittard",
    "pec zwolle": "Zwolle",
    "ado den haag": "Den Haag",
    "sc cambuur": "Cambuur",
    "go ahead eagles": "Go Ahead Eagles",
    # Portugal
    "sporting cp": "Sp Lisbon",
    "sporting lisbon": "Sp Lisbon",
    "sporting clube de portugal": "Sp Lisbon",
    "sl benfica": "Benfica",
    "fc porto": "Porto",
    "sc braga": "Sp Braga",
    "sporting braga": "Sp Braga",
    "vitoria guimaraes": "Guimaraes",
    "vitoria sc": "Guimaraes",
    "fc famalicao": "Famalicao",
    "casa pia ac": "Casa Pia",
    "estrela amadora": "Estrela",
    "cd nacional": "Nacional",
    "cd santa clara": "Santa Clara",
    "gd estoril praia": "Estoril",
    "fc arouca": "Arouca",
    "rio ave fc": "Rio Ave",
    "moreirense fc": "Moreirense",
    "gil vicente fc": "Gil Vicente",
    # Turkey / Belgium / Scotland / Greece
    "galatasaray": "Galatasaray",
    "fenerbahce": "Fenerbahce",
    "besiktas": "Besiktas",
    "trabzonspor": "Trabzonspor",
    "club brugge kv": "Club Brugge",
    "royal antwerp": "Antwerp",
    "rsc anderlecht": "Anderlecht",
    "krc genk": "Genk",
    "union saint gilloise": "St. Gilloise",
    "celtic fc": "Celtic",
    "rangers fc": "Rangers",
    "heart of midlothian": "Hearts",
    "olympiacos": "Olympiakos",
    "olympiacos piraeus": "Olympiakos",
    "panathinaikos": "Panathinaikos",
    "aek athens": "AEK",
    "paok": "PAOK",
}

STRIP_TOKENS = {
    "fc", "cf", "sc", "ac", "as", "ss", "us", "ud", "rc", "rcd", "cd", "sd",
    "sv", "tsg", "vfb", "vfl", "fsv", "bsc", "rb", "afc", "cfc", "kv", "rsc",
    "krc", "sl", "gd", "fk", "sk", "bk", "if", "ogc", "losc", "aj", "sco",
    "estac", "pec", "nec", "ado", "de", "la", "el", "1", "04", "05", "07", "1899", "1907", "1913", "29",
}


def normalize_name(name: str) -> str:
    if not name:
        return ""
    # Remove accents/diacritics
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode("ascii")
    s = s.lower().replace("&", " ").replace("-", " ").replace(".", " ").replace("'", "")
    s = re.sub(r"[^a-z0-9\s]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def core_tokens(name: str) -> set:
    norm = normalize_name(name)
    toks = [t for t in norm.split() if t not in STRIP_TOKENS and len(t) >= 2]
    return set(toks) if toks else set(norm.split())


def resolve_team_name(raw_name: str, known_teams: Iterable[str]) -> Optional[str]:
    """Resolves an ESPN / Odds-API team name to the closest canonical name in known_teams."""
    known_list = list(known_teams)
    if not raw_name or not known_list:
        return None

    # 1. Exact match
    if raw_name in known_list:
        return raw_name

    norm = normalize_name(raw_name)
    # 2. Explicit alias table
    if norm in EXPLICIT_ALIASES:
        cand = EXPLICIT_ALIASES[norm]
        if cand in known_list:
            return cand

    # 3. Normalized exact match
    norm_map = {normalize_name(k): k for k in known_list}
    if norm in norm_map:
        return norm_map[norm]

    # 4. Token-stripped core match
    q_toks = core_tokens(raw_name)
    if q_toks:
        for k in known_list:
            k_toks = core_tokens(k)
            if q_toks == k_toks:
                return k
            if len(q_toks) == 1 and len(k_toks) == 1:
                qt, kt = next(iter(q_toks)), next(iter(k_toks))
                if len(qt) >= 4 and len(kt) >= 4 and (qt in kt or kt in qt):
                    return k

    # 5. High-confidence fuzzy match (>= 0.80)
    best_k = None
    best_score = 0.0
    q_core = " ".join(sorted(q_toks))
    for k in known_list:
        k_core = " ".join(sorted(core_tokens(k)))
        sc = max(
            SequenceMatcher(None, norm, normalize_name(k)).ratio(),
            SequenceMatcher(None, q_core, k_core).ratio(),
        )
        if sc > best_score:
            best_score = sc
            best_k = k
    if best_score >= 0.80:
        return best_k
    return None
