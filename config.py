"""
HEAD COACH v46.2 Pro — 24/7 Full-Tracker Multi-Source Scout Agent (v4.3 — 56 Leagues, 100% Zero-API)
ZERO API KEY REQUIRED:
  - Live HT/FT Scores, 1H Stats, Free Pre-Match Odds & Always-Fresh All-Comp 7G History via ESPN
  - Men's Professional Leagues ONLY (Zero Women's Leagues, Zero Domestic Knockout Cups)
  - Tracks & Reports Live Win Rates for EVERY Over Goal Confirmation Light:
    Titanium Dual, Titanium (DG/GRT), Dual Green, Super Gold, Gold, Entry + Red Shields
  - Strictly Chronological CSV & Anti-Stale / Anti-Cup-Only 7G Guards
"""

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class LeagueConfig:
    code: str
    name_fa: str
    name_en: str
    espn_slug: str
    odds_api_key: str = ""
    is_cup: bool = False


TRACKED_LEAGUES: List[LeagueConfig] = [
    # --- Major European Leagues & UEFA League Phase ---
    LeagueConfig("E0",   "لیگ برتر انگلیس",          "Premier League",            "eng.1",            "soccer_epl"),
    LeagueConfig("SP1",  "لالیگا اسپانیا",            "La Liga",                   "esp.1",            "soccer_spain_la_liga"),
    LeagueConfig("I1",   "سری آ ایتالیا",             "Serie A",                   "ita.1",            "soccer_italy_serie_a"),
    LeagueConfig("D1",   "بوندس‌لیگا آلمان",          "Bundesliga",                "ger.1",            "soccer_germany_bundesliga"),
    LeagueConfig("F1",   "لیگ ۱ فرانسه",              "Ligue 1",                   "fra.1",            "soccer_france_ligue_one"),
    LeagueConfig("UCL",  "لیگ قهرمانان اروپا",        "Champions League",          "uefa.champions",   "soccer_uefa_champs_league", is_cup=True),
    LeagueConfig("UEL",  "لیگ اروپا",                 "Europa League",             "uefa.europa",      "soccer_uefa_europa_league", is_cup=True),
    LeagueConfig("UECL", "لیگ کنفرانس اروپا",          "Conference League",         "uefa.europa.conf", "",                          is_cup=True),

    # --- England & UK Lower Professional Leagues ---
    LeagueConfig("E1",   "چمپیونشیپ انگلیس",          "Championship",              "eng.2",            "soccer_efl_champ"),
    LeagueConfig("E2",   "لیگ ۱ انگلیس",              "EFL League One",            "eng.3",            ""),
    LeagueConfig("E3",   "لیگ ۲ انگلیس",              "EFL League Two",            "eng.4",            ""),
    LeagueConfig("EC",   "نشنال لیگ انگلیس",          "English National League",   "eng.5",            ""),
    LeagueConfig("SC0",  "لیگ برتر اسکاتلند",         "Scottish Prem",             "sco.1",            "soccer_spl"),
    LeagueConfig("SC1",  "چمپیونشیپ اسکاتلند",        "Scottish Championship",     "sco.2",            ""),

    # --- Secondary & Other European Domestic Leagues ---
    LeagueConfig("N1",   "اردیویسه هلند",             "Eredivisie",                "ned.1",            "soccer_netherlands_eredivisie"),
    LeagueConfig("N2",   "دسته ۲ هلند",               "Eerste Divisie",            "ned.2",            ""),
    LeagueConfig("P1",   "لیگ برتر پرتغال",           "Primeira Liga",             "por.1",            "soccer_portugal_primeira_liga"),
    LeagueConfig("D2",   "بوندس‌لیگا ۲ آلمان",        "2. Bundesliga",             "ger.2",            "soccer_germany_bundesliga2"),
    LeagueConfig("SP2",  "سگوندا اسپانیا",            "La Liga 2",                 "esp.2",            "soccer_spain_segunda_division"),
    LeagueConfig("I2",   "سری بی ایتالیا",            "Serie B",                   "ita.2",            "soccer_italy_serie_b"),
    LeagueConfig("F2",   "لیگ ۲ فرانسه",              "Ligue 2",                   "fra.2",            "soccer_france_ligue_two"),
    LeagueConfig("T1",   "سوپرلیگ ترکیه",             "Super Lig",                 "tur.1",            "soccer_turkey_super_league"),
    LeagueConfig("B1",   "ژوپیلر لیگ بلژیک",          "Belgian Pro League",        "bel.1",            "soccer_belgium_first_div"),
    LeagueConfig("G1",   "سوپرلیگ یونان",             "Greek Super League",        "gre.1",            "soccer_greece_super_league"),
    LeagueConfig("AUT",  "بوندس‌لیگا اتریش",          "Austrian Bundesliga",       "aut.1",            ""),
    LeagueConfig("DEN",  "سوپرلیگ دانمارک",           "Danish Superliga",          "den.1",            ""),
    LeagueConfig("NOR",  "الیت‌سرین نروژ",            "Norwegian Eliteserien",     "nor.1",            ""),
    LeagueConfig("SWE",  "آلسونسکان سوئد",            "Swedish Allsvenskan",       "swe.1",            ""),
    LeagueConfig("RUS",  "لیگ برتر روسیه",            "Russian Premier League",    "rus.1",            ""),
    LeagueConfig("CZE",  "لیگ برتر چک",               "Czech First League",        "cze.1",            ""),
    LeagueConfig("ROU",  "لیگ ۱ رومانی",              "Romanian Liga I",           "rou.1",            ""),

    # --- Asia, Oceania & Africa Leagues ---
    LeagueConfig("JPN",  "جی-لیگ ژاپن",               "J1 League",                 "jpn.1",            ""),
    LeagueConfig("KOR",  "کی-لیگ کره جنوبی",          "K League 1",                "kor.1",            ""),
    LeagueConfig("KSA",  "لیگ حرفه‌ای عربستان",        "Saudi Pro League",          "ksa.1",            ""),
    LeagueConfig("CHN",  "سوپرلیگ چین",               "Chinese Super League",      "chn.1",            ""),
    LeagueConfig("AUS",  "ای-لیگ استرالیا",           "A-League",                  "aus.1",            "soccer_australia_aleague"),
    LeagueConfig("IND",  "سوپرلیگ هند",               "Indian Super League",       "ind.1",            ""),
    LeagueConfig("THA",  "لیگ برتر تایلند",           "Thai League 1",             "tha.1",            ""),
    LeagueConfig("RSA",  "لیگ برتر آفریقای جنوبی",    "South African Premiership", "rsa.1",            ""),

    # --- Americas Leagues (24/7 Overnight Coverage) ---
    LeagueConfig("MLS",  "لیگ MLS آمریکا",            "MLS",                       "usa.1",            "soccer_usa_mls"),
    LeagueConfig("USL",  "چمپیونشیپ USL آمریکا",      "USL Championship",          "usa.usl.1",        ""),
    LeagueConfig("MEX",  "لیگا MX مکزیک",             "Liga MX",                   "mex.1",            "soccer_mexico_ligamx"),
    LeagueConfig("MEX2", "دسته ۲ مکزیک",              "Liga de Expansion MX",      "mex.2",            ""),
    LeagueConfig("BRA",  "سری آ برزیل",               "Brasileirao",               "bra.1",            "soccer_brazil_campeonato"),
    LeagueConfig("BRA2", "سری بی برزیل",              "Brasileirao Serie B",       "bra.2",            ""),
    LeagueConfig("ARG",  "لیگ برتر آرژانتین",         "Liga Profesional",          "arg.1",            "soccer_argentina_primera_division"),
    LeagueConfig("COL",  "لیگ برتر کلمبیا",           "Colombian Primera A",       "col.1",            ""),
    LeagueConfig("CHI",  "لیگ برتر شیلی",             "Chilean Primera",           "chi.1",            ""),
    LeagueConfig("URU",  "لیگ برتر اروگوئه",          "Uruguayan Primera",         "uru.1",            ""),
    LeagueConfig("PAR",  "لیگ برتر پاراگوئه",         "Paraguayan Primera",        "par.1",            ""),
    LeagueConfig("PER",  "لیگ برتر پرو",              "Peruvian Liga 1",           "per.1",            ""),
    LeagueConfig("ECU",  "لیگ برتر اکوادور",          "Ecuadorian LigaPro",        "ecu.1",            ""),
    LeagueConfig("BOL",  "لیگ برتر بولیوی",           "Bolivian Liga Profesional", "bol.1",            ""),
    LeagueConfig("VEN",  "لیگ برتر ونزوئلا",          "Venezuelan Primera",        "ven.1",            ""),
    LeagueConfig("CRC",  "لیگ برتر کاستاریکا",        "Costa Rican Primera",       "crc.1",            ""),
    LeagueConfig("SLV",  "لیگ برتر السالوادور",       "Salvadoran Primera",        "slv.1",            ""),
]

# Maps domestic league prefix (e.g. 'D1' from 'D1_2026') -> ESPN slug so UCL/UEL teams ALWAYS merge domestic games!
LEAGUE_CODE_TO_ESPN_SLUG: Dict[str, str] = {
    lg.code: lg.espn_slug for lg in TRACKED_LEAGUES if not lg.is_cup
}

PREFERRED_BOOKMAKERS = [
    "pinnacle",
    "betfair_ex_eu",
    "onexbet",
    "1xbet",
    "marathonbet",
    "bet365",
    "unibet_eu",
    "williamhill",
]

MAX_LATE_HT_MINUTE = 52
MAX_HISTORY_GAMES_PER_TEAM = 12

# Freshness & Anti-Stale CSV Guards:
ESPN_RESYNC_TTL_HOURS = 18
MAX_UNSYNCED_G1_STALE_DAYS = 14
MAX_ABSOLUTE_G1_AGE_DAYS = 35
CUP_ONLY_AVG_GAP_DAYS = 11.5

# Alert levels:
DEFAULT_ALERT_LEVEL = "all"
DEFAULT_FT_NOTIFY_LEVEL = "all_confirmed"
