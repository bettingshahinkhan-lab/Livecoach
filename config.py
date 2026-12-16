"""
HEAD COACH v46.2 Pro — 24/7 Full-Tracker Multi-Source Scout Agent (v4.1 — 27 Leagues, 100% Zero-API)
ZERO API KEY REQUIRED:
  - Live HT/FT Scores, 1H Stats, Free Pre-Match Odds & Always-Fresh All-Comp 7G History via ESPN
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
    # --- Major European Leagues & UEFA Cups ---
    LeagueConfig("E0",   "لیگ برتر انگلیس",      "Premier League",     "eng.1",            "soccer_epl"),
    LeagueConfig("SP1",  "لالیگا اسپانیا",        "La Liga",            "esp.1",            "soccer_spain_la_liga"),
    LeagueConfig("I1",   "سری آ ایتالیا",         "Serie A",            "ita.1",            "soccer_italy_serie_a"),
    LeagueConfig("D1",   "بوندس‌لیگا آلمان",      "Bundesliga",         "ger.1",            "soccer_germany_bundesliga"),
    LeagueConfig("F1",   "لیگ ۱ فرانسه",          "Ligue 1",            "fra.1",            "soccer_france_ligue_one"),
    LeagueConfig("UCL",  "لیگ قهرمانان اروپا",    "Champions League",   "uefa.champions",   "soccer_uefa_champs_league", is_cup=True),
    LeagueConfig("UEL",  "لیگ اروپا",             "Europa League",      "uefa.europa",      "soccer_uefa_europa_league", is_cup=True),
    LeagueConfig("UECL", "لیگ کنفرانس اروپا",      "Conference League",  "uefa.europa.conf", "",                          is_cup=True),
    # --- Secondary European Leagues ---
    LeagueConfig("N1",   "اردیویسه هلند",         "Eredivisie",         "ned.1",            "soccer_netherlands_eredivisie"),
    LeagueConfig("P1",   "لیگ برتر پرتغال",       "Primeira Liga",      "por.1",            "soccer_portugal_primeira_liga"),
    LeagueConfig("E1",   "چمپیونشیپ انگلیس",      "Championship",       "eng.2",            "soccer_efl_champ"),
    LeagueConfig("D2",   "بوندس‌لیگا ۲ آلمان",    "2. Bundesliga",      "ger.2",            "soccer_germany_bundesliga2"),
    LeagueConfig("SP2",  "سگوندا اسپانیا",        "La Liga 2",          "esp.2",            "soccer_spain_segunda_division"),
    LeagueConfig("I2",   "سری بی ایتالیا",        "Serie B",            "ita.2",            "soccer_italy_serie_b"),
    LeagueConfig("F2",   "لیگ ۲ فرانسه",          "Ligue 2",            "fra.2",            "soccer_france_ligue_two"),
    LeagueConfig("T1",   "سوپرلیگ ترکیه",         "Super Lig",          "tur.1",            "soccer_turkey_super_league"),
    LeagueConfig("B1",   "ژوپیلر لیگ بلژیک",      "Belgian Pro League", "bel.1",            "soccer_belgium_first_div"),
    LeagueConfig("SC0",  "لیگ برتر اسکاتلند",     "Scottish Prem",      "sco.1",            "soccer_spl"),
    LeagueConfig("G1",   "سوپرلیگ یونان",         "Greek Super League", "gre.1",            "soccer_greece_super_league"),
    # --- 24/7 Americas & Oceania Leagues ---
    LeagueConfig("MLS",  "لیگ MLS آمریکا",        "MLS",                "usa.1",            "soccer_usa_mls"),
    LeagueConfig("MEX",  "لیگا MX مکزیک",         "Liga MX",            "mex.1",            "soccer_mexico_ligamx"),
    LeagueConfig("BRA",  "سری آ برزیل",           "Brasileirao",        "bra.1",            "soccer_brazil_campeonato"),
    LeagueConfig("ARG",  "لیگ برتر آرژانتین",     "Liga Profesional",   "arg.1",            "soccer_argentina_primera_division"),
    LeagueConfig("AUS",  "ای-لیگ استرالیا",       "A-League",           "aus.1",            "soccer_australia_aleague"),
    # --- Asia Leagues (Zero-API Free ESPN; skipped cleanly if no pre-match odds) ---
    LeagueConfig("JPN",  "جی-لیگ ژاپن",           "J1 League",          "jpn.1",            ""),
    LeagueConfig("KOR",  "کی-لیگ کره جنوبی",      "K League 1",         "kor.1",            ""),
    LeagueConfig("KSA",  "لیگ حرفه‌ای عربستان",    "Saudi Pro League",   "ksa.1",            ""),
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
# - Always re-check ESPN overall schedule if team wasn't synced within 18 hours OR latest game > 2 days old
ESPN_RESYNC_TTL_HOURS = 18
# - If ESPN sync FAILS (offline/empty) and local G1 is older than 14 days, REJECT match (never use 1-month-old CSV!)
MAX_UNSYNCED_G1_STALE_DAYS = 14
# - Even if ESPN returned games, reject if newest game G1 is > 35 days old (off-season/dead history)
MAX_ABSOLUTE_G1_AGE_DAYS = 35
# - For UEFA cups (UCL/UEL/UECL), if all 7 games are from the SAME cup (avg gap >= 11.5 days), flag as cup-only!
CUP_ONLY_AVG_GAP_DAYS = 11.5

# Alert levels:
# - HT_ALERT_LEVEL default = "all" -> Sends HT alert for EVERY Over-confirmed light (Titanium, Dual Green, Super Gold, Gold, Entry; NEVER Red Shields!)
#   User can narrow HT alerts to "strong" or "titanium_only" via GitHub Variable `ALERT_LEVEL`.
# - FT_NOTIFY_LEVEL default = "all_confirmed" -> Sends FT result card + Full Win-Rate table for EVERY Over-confirmed match!
DEFAULT_ALERT_LEVEL = "all"
DEFAULT_FT_NOTIFY_LEVEL = "all_confirmed"
