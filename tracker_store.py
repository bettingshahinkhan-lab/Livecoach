"""
Closed-Loop Full-Time Tracker, Multi-Light Win-Rate Engine & Strictly Chronological CSV Writer (v4)
- Tracks EVERY Over Goal Confirmation Light separately:
  * Primary Light: TITANIUM_DUAL, TITANIUM, DUAL_GREEN, SUPER_GOLD, GOLD, ENTRY (+ RED_SHIELD)
  * 2nd Half Tab (5G): TITANIUM (DG00-15), SUPER_GOLD, GOLD, ENTRY, ALL 2H CONFIRMED, O1.5 DIAMOND
  * Goal Reason Tab (7G): TITANIUM (GRT01-09), SUPER_GOLD, GOLD, ENTRY, ALL 7G CONFIRMED, RED SHIELDS
- Rewrites data/live_backtest_dataset.csv strictly deduplicated & sorted chronologically by DateUTC + KickoffUTC
  so dates are NEVER shuffled, NEVER duplicated, and NEVER missing!
"""

import csv
import datetime as dt
import os
from typing import Dict, List, Tuple

from engine_v46 import AnalysisOutput, GameRecord

CSV_HEADER = [
    "EventID", "DateUTC", "KickoffUTC", "League", "Home", "Away", "HT", "FT", "G2H",
    "O05_Result", "O15_Result", "OddsH", "OddsA", "InvSum",
    "EntryLight", "HasOverConfirm", "SH_Tier", "DG_Rules", "O15_Diamond",
    "GR_Tier", "GRT_Rules", "G_Reasons", "Red_Shields",
    "AlertedHT", "Shots1H", "SOT1H", "Corners1H", "Red1H",
    "Home7G_Range", "Away7G_Range", "Home7G", "Away7G",
]

CONFIRMED_TIERS = ("TITANIUM", "SUPER_GOLD", "GOLD", "ENTRY")
CONFIRMED_LIGHTS = ("TITANIUM_DUAL", "TITANIUM", "DUAL_GREEN", "SUPER_GOLD", "GOLD", "ENTRY")


def has_any_over_confirmation(res: AnalysisOutput) -> bool:
    """True if EITHER tab confirmed an Over 0.5 2H entry (Titanium, Super Gold, Gold, Entry) without a blocking Red Shield."""
    if res.is_titanium or res.o15_diamond:
        return True
    if res.is_red_shield:
        return False
    return (res.sh_tier in CONFIRMED_TIERS) or (res.gr_tier in CONFIRMED_TIERS)


def compact_games_str(games_chron: List[GameRecord]) -> str:
    recent = list(reversed(games_chron[-7:]))
    return " ".join(f"{g.hts}{g.htc}{g.fts}{g.ftc}" for g in recent)


def games_date_range_str(raw_games_chron: List[Dict]) -> str:
    recent = raw_games_chron[-7:]
    dates = [str(g.get("date", ""))[:10] for g in recent if g.get("date")]
    if not dates:
        return ""
    return f"{dates[0]}..{dates[-1]} ({len(dates)}G)"


def build_pending_record(
    event_id: str,
    league_code: str,
    league_name_fa: str,
    espn_slug: str,
    kickoff_utc: str,
    res: AnalysisOutput,
    was_alerted_ht: bool,
    home_hist_chron: List[GameRecord],
    away_hist_chron: List[GameRecord],
    home_raw_chron: List[Dict],
    away_raw_chron: List[Dict],
    odds_source: str,
    now_utc: dt.datetime,
) -> Dict:
    ko_clean = str(kickoff_utc or now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"))
    date_utc = ko_clean[:10] if len(ko_clean) >= 10 else now_utc.strftime("%Y-%m-%d")
    return {
        "event_id": str(event_id),
        "league_code": league_code,
        "league_name_fa": league_name_fa,
        "espn_slug": espn_slug,
        "date_utc": date_utc,
        "kickoff_utc": ko_clean,
        "evaluated_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "home_name": res.home_name,
        "away_name": res.away_name,
        "lh": res.lh,
        "la": res.la,
        "oh": res.oh,
        "oa": res.oa,
        "inv_sum": res.inv_sum,
        "odds_source": odds_source,
        "signal_grade": res.signal_grade,
        "has_over_confirm": has_any_over_confirmation(res),
        "is_titanium": res.is_titanium,
        "is_dual_green": res.is_dual_green,
        "is_red_shield": res.is_red_shield,
        "sh_tier": res.sh_tier,
        "dg_rules": res.dg_rules,
        "o15_diamond": res.o15_diamond,
        "gr_tier": res.gr_tier,
        "grt_rules": res.grt_rules,
        "g_reasons": res.g_reasons,
        "red_shields": res.red_shields,
        "was_alerted": bool(was_alerted_ht),
        "shots_h": res.shots_h,
        "shots_a": res.shots_a,
        "sot_h": res.sot_h,
        "sot_a": res.sot_a,
        "corners_h": res.corners_h,
        "corners_a": res.corners_a,
        "red_h": res.red_h,
        "red_a": res.red_a,
        "home_7g_range": games_date_range_str(home_raw_chron),
        "away_7g_range": games_date_range_str(away_raw_chron),
        "home_7g": compact_games_str(home_hist_chron),
        "away_7g": compact_games_str(away_hist_chron),
    }


def settle_pending_match(pending_rec: Dict, fth: int, fta: int, settled_utc: dt.datetime) -> Dict:
    lh = int(pending_rec["lh"])
    la = int(pending_rec["la"])
    fth = max(lh, int(fth))
    fta = max(la, int(fta))
    g2h = (fth - lh) + (fta - la)
    o05_win = g2h >= 1
    o15_win = g2h >= 2

    settled = dict(pending_rec)
    settled.update({
        "fth": fth,
        "fta": fta,
        "g2h": g2h,
        "o05_win": o05_win,
        "o15_win": o15_win,
        "settled_utc": settled_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
    })
    return settled


def dedupe_and_sort_settled(settled_list: List[Dict]) -> List[Dict]:
    """Deduplicates settled matches by (league_code, event_id) and sorts strictly chronologically."""
    by_id: Dict[str, Dict] = {}
    for rec in settled_list:
        key = f"{rec.get('league_code', '')}_{rec.get('event_id', '')}"
        by_id[key] = rec
    return sorted(
        by_id.values(),
        key=lambda x: (
            str(x.get("date_utc", "")),
            str(x.get("kickoff_utc", "")),
            str(x.get("evaluated_utc", "")),
            str(x.get("event_id", "")),
        ),
    )


def rewrite_sorted_csv(csv_path: str, settled_list: List[Dict]) -> int:
    """
    Rewrites data/live_backtest_dataset.csv cleanly in strict chronological order with zero duplicates!
    Guarantees CSV dates are NEVER shuffled or out-of-order.
    """
    ordered = dedupe_and_sort_settled(settled_list)
    os.makedirs(os.path.dirname(csv_path), exist_ok=True)
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(CSV_HEADER)
        for rec in ordered:
            w.writerow([
                rec.get("event_id", ""),
                rec.get("date_utc", ""),
                rec.get("kickoff_utc", ""),
                rec.get("league_code", ""),
                rec.get("home_name", ""),
                rec.get("away_name", ""),
                f"{rec.get('lh', 0)}-{rec.get('la', 0)}",
                f"{rec.get('fth', 0)}-{rec.get('fta', 0)}",
                rec.get("g2h", 0),
                "WIN" if rec.get("o05_win") else "LOSS",
                "WIN" if rec.get("o15_win") else "LOSS",
                f"{float(rec.get('oh', 0)):.2f}",
                f"{float(rec.get('oa', 0)):.2f}",
                f"{float(rec.get('inv_sum', 0)):.3f}",
                rec.get("signal_grade", ""),
                "YES" if rec.get("has_over_confirm") else "NO",
                rec.get("sh_tier", ""),
                "+".join(rec.get("dg_rules") or []),
                "YES" if rec.get("o15_diamond") else "NO",
                rec.get("gr_tier", ""),
                "+".join(rec.get("grt_rules") or []),
                "+".join(rec.get("g_reasons") or []),
                "+".join(rec.get("red_shields") or []),
                "YES" if rec.get("was_alerted") else "NO",
                f"{rec.get('shots_h', 0)}-{rec.get('shots_a', 0)}",
                f"{rec.get('sot_h', 0)}-{rec.get('sot_a', 0)}",
                f"{rec.get('corners_h', 0)}-{rec.get('corners_a', 0)}",
                f"{rec.get('red_h', 0)}-{rec.get('red_a', 0)}",
                rec.get("home_7g_range", ""),
                rec.get("away_7g_range", ""),
                rec.get("home_7g", ""),
                rec.get("away_7g", ""),
            ])
    return len(ordered)


def compute_live_stats(settled_list: List[Dict]) -> Dict[str, Tuple[int, int, float]]:
    """
    Computes (wins, total, pct) for EVERY Over Goal light AND both tabs individually!
    """
    ordered = dedupe_and_sort_settled(settled_list)

    def _calc(items: List[Dict], key: str = "o05_win") -> Tuple[int, int, float]:
        n = len(items)
        if n == 0:
            return (0, 0, 0.0)
        w = sum(1 for x in items if x.get(key))
        return (w, n, round(100.0 * w / n, 1))

    def _is_confirmed(x: Dict) -> bool:
        if "has_over_confirm" in x:
            return bool(x["has_over_confirm"])
        return x.get("signal_grade") in CONFIRMED_LIGHTS

    return {
        # Overall & Combined Entry Lights
        "total_collected": _calc(ordered),
        "all_over_confirmed": _calc([x for x in ordered if _is_confirmed(x)]),
        "alerted": _calc([x for x in ordered if x.get("was_alerted")]),
        "light_titanium_dual": _calc([x for x in ordered if x.get("signal_grade") == "TITANIUM_DUAL"]),
        "titanium_any": _calc([x for x in ordered if x.get("is_titanium")]),
        "light_dual_green": _calc([x for x in ordered if x.get("signal_grade") == "DUAL_GREEN"]),
        "light_super_gold": _calc([x for x in ordered if x.get("signal_grade") == "SUPER_GOLD"]),
        "light_gold": _calc([x for x in ordered if x.get("signal_grade") == "GOLD"]),
        "light_entry": _calc([x for x in ordered if x.get("signal_grade") == "ENTRY"]),
        # 2nd Half Tab (5G) per Tier
        "sh_titanium": _calc([x for x in ordered if x.get("dg_rules")]),
        "sh_super_gold": _calc([x for x in ordered if x.get("sh_tier") == "SUPER_GOLD"]),
        "sh_gold": _calc([x for x in ordered if x.get("sh_tier") == "GOLD"]),
        "sh_entry": _calc([x for x in ordered if x.get("sh_tier") == "ENTRY"]),
        "sh_confirmed": _calc([x for x in ordered if x.get("sh_tier") in CONFIRMED_TIERS]),
        "o15_diamond": _calc([x for x in ordered if x.get("o15_diamond")], key="o15_win"),
        # Goal Reason Tab (7G) per Tier
        "gr_titanium": _calc([x for x in ordered if x.get("grt_rules")]),
        "gr_super_gold": _calc([x for x in ordered if x.get("gr_tier") == "SUPER_GOLD"]),
        "gr_gold": _calc([x for x in ordered if x.get("gr_tier") == "GOLD"]),
        "gr_entry": _calc([x for x in ordered if x.get("gr_tier") == "ENTRY"]),
        "gr_confirmed": _calc([x for x in ordered if x.get("gr_tier") in CONFIRMED_TIERS]),
        # Red Shields (T1-T5)
        "red_shields": _calc([x for x in ordered if x.get("is_red_shield")]),
    }
