"""
Multi-Source Strict Pre-Match 1X2 Odds Manager (v3 — ZERO API KEY REQUIRED!)
Source Priority:
  1. FREE ESPN Pre-Match Odds (from scoreboard `odds` / summary `pickcenter`) — 100% Free, 0 API Key!
  2. OPTIONAL The Odds API (Pinnacle / Betfair / 1xBet) — only used if user provides ODDS_API_KEY.
STRICT ANTI-IN-PLAY GUARD:
  - Odds are ONLY locked when `now_utc < commence_time - 1 min` (strictly before kickoff!).
  - Once a fixture kicks off, its pre-match odds are LOCKED and NEVER overwritten with live HT odds.
"""

import datetime as dt
import json
import os
from statistics import median
from typing import Dict, List, Optional, Tuple
import requests

from config import PREFERRED_BOOKMAKERS
from team_matcher import normalize_name, resolve_team_name

ODDS_API_URL = "https://api.the-odds-api.com/v4/sports/{sport_key}/odds/"


def parse_iso_utc(ts: str) -> Optional[dt.datetime]:
    if not ts:
        return None
    try:
        s = str(ts).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        d = dt.datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return d.astimezone(dt.timezone.utc)
    except Exception:
        return None


def is_strictly_prematch(commence_time_iso: str, now_utc: Optional[dt.datetime] = None) -> bool:
    kickoff = parse_iso_utc(commence_time_iso)
    if kickoff is None:
        return False
    ref = now_utc or dt.datetime.now(dt.timezone.utc)
    return ref < (kickoff - dt.timedelta(minutes=1))


def load_odds_cache(cache_path: str, today_str: str) -> Dict:
    if os.path.exists(cache_path):
        try:
            data = json.load(open(cache_path, "r", encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("leagues"), dict):
                return data
        except Exception:
            pass
    return {"date": today_str, "leagues": {}, "fetched_leagues_today": []}


def prune_old_odds_cache(cache_data: Dict, now_utc: dt.datetime) -> None:
    today_str = now_utc.strftime("%Y-%m-%d")
    if cache_data.get("date") != today_str:
        cache_data["date"] = today_str
        cache_data["fetched_leagues_today"] = []

    cutoff = now_utc - dt.timedelta(hours=36)
    leagues = cache_data.setdefault("leagues", {})
    for sk in list(leagues.keys()):
        cleaned = {}
        for k, rec in (leagues.get(sk) or {}).items():
            ko = parse_iso_utc(rec.get("commence_time", ""))
            if ko is None or ko >= cutoff:
                cleaned[k] = rec
        leagues[sk] = cleaned


def save_odds_cache(cache_path: str, cache_data: Dict) -> None:
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(cache_data, f, ensure_ascii=False, indent=2)


def lock_espn_prematch_odds(
    league_code: str,
    event_id: str,
    home_name: str,
    away_name: str,
    commence_time: str,
    odds_triple: Optional[Tuple[float, float, float]],
    cache_data: Dict,
    now_utc: Optional[dt.datetime] = None,
) -> bool:
    """
    Continuously tracks FREE ESPN pre-match 1X2 odds right up until kickoff (true Closing Line!)
    so lineup changes / late injuries 30-60 mins before kickoff are always captured.
    - Hard-blocks any update once kickoff begins (`now_utc >= commence_time - 1 min`).
    - Preserves `opening_oh / opening_oa` (first pre-match capture) to track pre-match line movement.
    - Returns True ONLY when inserting a new fixture or when closing odds actually changed.
    """
    if not odds_triple:
        return False
    oh, od, oa = round(float(odds_triple[0]), 2), round(float(odds_triple[1]), 2), round(float(odds_triple[2]), 2)
    if oh <= 1.01 or oa <= 1.01:
        return False
    ref = now_utc or dt.datetime.now(dt.timezone.utc)
    if not is_strictly_prematch(commence_time, now_utc=ref):
        return False

    bucket = cache_data.setdefault("leagues", {}).setdefault(league_code, {})
    key = f"{normalize_name(home_name)}__{normalize_name(away_name)}"
    existing = bucket.get(key)
    if existing and existing.get("source") == "odds_api_sharp":
        return False

    open_oh = float(existing.get("opening_oh", existing.get("oh", oh))) if existing else oh
    open_oa = float(existing.get("opening_oa", existing.get("oa", oa))) if existing else oa

    # Avoid unnecessary dirty flag if odds did not change at all
    changed = (
        existing is None
        or round(float(existing.get("oh", 0)), 2) != oh
        or round(float(existing.get("oa", 0)), 2) != oa
        or round(float(existing.get("od", 0)), 2) != od
    )

    bucket[key] = {
        "event_id": str(event_id),
        "home_team": home_name,
        "away_team": away_name,
        "oh": oh,
        "od": od,
        "oa": oa,
        "opening_oh": round(open_oh, 2),
        "opening_oa": round(open_oa, 2),
        "commence_time": commence_time,
        "captured_utc": ref.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "espn_closing_prematch",
        "is_prematch_locked": True,
    }
    return changed


def extract_1x2_from_odds_event(event: Dict) -> Optional[Tuple[float, float, float]]:
    home_team = str(event.get("home_team", ""))
    away_team = str(event.get("away_team", ""))
    bms = event.get("bookmakers") or []
    if not bms:
        return None

    sharp_h, sharp_d, sharp_a = [], [], []
    all_h, all_d, all_a = [], [], []

    for bm in bms:
        bm_key = str(bm.get("key", "")).lower()
        markets = bm.get("markets") or []
        h2h = next((m for m in markets if m.get("key") == "h2h"), None)
        if not h2h:
            continue
        oh = od = oa = None
        for out in (h2h.get("outcomes") or []):
            nm = str(out.get("name", ""))
            try:
                price = float(out.get("price", 0))
            except (ValueError, TypeError):
                continue
            if price <= 1.01:
                continue
            if nm == home_team:
                oh = price
            elif nm == away_team:
                oa = price
            elif nm.lower() == "draw":
                od = price
        if oh and oa:
            all_h.append(oh)
            all_a.append(oa)
            if od:
                all_d.append(od)
            if bm_key in PREFERRED_BOOKMAKERS:
                sharp_h.append(oh)
                sharp_a.append(oa)
                if od:
                    sharp_d.append(od)

    use_h = sharp_h if sharp_h else all_h
    use_a = sharp_a if sharp_a else all_a
    use_d = sharp_d if sharp_d else all_d
    if not use_h or not use_a:
        return None
    return (
        round(float(median(use_h)), 2),
        round(float(median(use_d)), 2) if use_d else 0.0,
        round(float(median(use_a)), 2),
    )


def merge_prematch_events_into_cache(
    league_code: str,
    raw_events: list,
    cache_data: Dict,
    now_utc: Optional[dt.datetime] = None,
) -> Tuple[int, int]:
    ref = now_utc or dt.datetime.now(dt.timezone.utc)
    lg_bucket = cache_data.setdefault("leagues", {}).setdefault(league_code, {})
    saved = 0
    skipped_live = 0
    for ev in raw_events:
        commence = str(ev.get("commence_time", ""))
        h_name = str(ev.get("home_team", ""))
        a_name = str(ev.get("away_team", ""))
        key = f"{normalize_name(h_name)}__{normalize_name(a_name)}"
        if not is_strictly_prematch(commence, now_utc=ref):
            skipped_live += 1
            continue
        triple = extract_1x2_from_odds_event(ev)
        if not triple:
            continue
        lg_bucket[key] = {
            "home_team": h_name,
            "away_team": a_name,
            "oh": triple[0],
            "od": triple[1],
            "oa": triple[2],
            "commence_time": commence,
            "captured_utc": ref.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source": "odds_api_sharp",
            "is_prematch_locked": True,
        }
        saved += 1
    return saved, skipped_live


def maybe_enrich_with_odds_api(
    league_code: str,
    sport_key: str,
    api_key: str,
    cache_data: Dict,
    timeout: int = 12,
) -> bool:
    """Optional secondary sharp-odds enrichment ONLY if user provided ODDS_API_KEY."""
    if not api_key or not sport_key:
        return False
    fetched = cache_data.setdefault("fetched_leagues_today", [])
    if sport_key in fetched:
        return False
    try:
        resp = requests.get(
            ODDS_API_URL.format(sport_key=sport_key),
            params={"apiKey": api_key, "regions": "eu", "markets": "h2h", "oddsFormat": "decimal"},
            timeout=timeout,
        )
        if resp.status_code != 200:
            return False
        saved, skipped = merge_prematch_events_into_cache(league_code, resp.json(), cache_data)
        fetched.append(sport_key)
        print(f"[ODDS API OPTIONAL] {league_code}: locked {saved} sharp pre-match (skipped {skipped} live)")
        return saved > 0
    except Exception:
        return False


def lookup_match_odds(
    home_name: str,
    away_name: str,
    league_odds_map: Dict[str, Dict],
    event_id: str = "",
) -> Optional[Tuple[float, float, str]]:
    """Returns (oh, oa, source) from locked pre-match odds."""
    if not league_odds_map:
        return None

    # 1. Exact ESPN event_id match
    if event_id:
        for rec in league_odds_map.values():
            if str(rec.get("event_id", "")) == str(event_id):
                return float(rec["oh"]), float(rec["oa"]), str(rec.get("source", "espn_free_prematch"))

    # 2. Direct normalized team pair
    direct_key = f"{normalize_name(home_name)}__{normalize_name(away_name)}"
    if direct_key in league_odds_map:
        rec = league_odds_map[direct_key]
        return float(rec["oh"]), float(rec["oa"]), str(rec.get("source", "prematch"))

    # 3. Alias/fuzzy team match
    all_homes = [rec["home_team"] for rec in league_odds_map.values()]
    matched_h = resolve_team_name(home_name, all_homes)
    if matched_h:
        for rec in league_odds_map.values():
            if rec["home_team"] == matched_h:
                if resolve_team_name(away_name, [rec["away_team"]]):
                    return float(rec["oh"]), float(rec["oa"]), str(rec.get("source", "prematch"))
    return None


def lookup_match_odds_detail(
    home_name: str,
    away_name: str,
    league_odds_map: Dict[str, Dict],
    event_id: str = "",
) -> Optional[Dict]:
    """Returns full locked pre-match odds record including closing (oh/oa) and opening (opening_oh/opening_oa)."""
    if not league_odds_map:
        return None
    if event_id:
        for rec in league_odds_map.values():
            if str(rec.get("event_id", "")) == str(event_id):
                return rec
    direct_key = f"{normalize_name(home_name)}__{normalize_name(away_name)}"
    if direct_key in league_odds_map:
        return league_odds_map[direct_key]
    all_homes = [rec["home_team"] for rec in league_odds_map.values()]
    matched_h = resolve_team_name(home_name, all_homes)
    if matched_h:
        for rec in league_odds_map.values():
            if rec["home_team"] == matched_h:
                if resolve_team_name(away_name, [rec["away_team"]]):
                    return rec
    return None
