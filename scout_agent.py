"""
HEAD COACH v46.2 Pro — 24/7 Full-Tracker Multi-Source Autonomous Scout (v4.4)
Key Guarantees:
  1. EVERY Over Goal Confirmation Light is tracked & win-rate reported at FT:
     Titanium Dual, Titanium (DG/GRT), Dual Green, Super Gold, Gold, Entry (+ Red Shields audit).
  2. Gorgeous Persian Telegram cards on BOTH HT (entry) and FT (settlement with exact Entry Light & live Win Rates).
  3. Always-Fresh Overall 7G Team Form (Even in Champions League / Europa League!):
     - Always fetches a team's overall last 7 matches across ALL competitions (League + UCL/UEL + Cups),
       never "last 7 Champions League games only"!
     - Strict Date + Timezone-Shift Deduplication (v4.4): Self-heals existing team_history_7g.json
       and prevents CSV + ESPN opponent-name mismatches from duplicating games!
     - Anti-Stale CSV Guard: Never blindly trusts 1-month-old CSV entries or skipped matches;
       forces fresh ESPN resync whenever stale, and cleanly skips if fresh verified history is unavailable!
  4. Live 1H Pressure Radar & Market Guard (v4.4):
     - Appends 1H Attacking Pressure Score, Cold-Tempo SOT Guard, Favorite 0-SOT Warning,
       Pre-Match Favorite Odds Drift %, Draw Odds (OddsD) Tempo Check, and 1-0 Favorite HT Guard
       directly to every HT Telegram card without breaking existing modules.
  5. Strictly Chronological, Deduplicated CSV (`data/live_backtest_dataset.csv`) sorted by DateUTC + KickoffUTC.
"""

import argparse
import datetime as dt
import json
import os
import sys
from typing import Dict, List, Optional, Tuple

from config import (
    DEFAULT_ALERT_LEVEL,
    DEFAULT_FT_NOTIFY_LEVEL,
    ESPN_RESYNC_TTL_HOURS,
    LEAGUE_CODE_TO_ESPN_SLUG,
    MAX_ABSOLUTE_G1_AGE_DAYS,
    MAX_HISTORY_GAMES_PER_TEAM,
    MAX_UNSYNCED_G1_STALE_DAYS,
    TRACKED_LEAGUES,
)
from engine_v46 import AnalysisOutput, GameRecord, analyze_halftime
from espn_client import (
    LiveMatchEvent,
    fetch_event_final_score,
    fetch_event_live_stats,
    fetch_event_prematch_odds_espn,
    fetch_league_scoreboard,
    fetch_team_overall_recent_games_espn,
    is_cup_only_sparse_history,
    merge_and_sort_team_games,
)
from odds_client import (
    load_odds_cache,
    lock_espn_prematch_odds,
    lookup_match_odds,
    lookup_match_odds_detail,
    maybe_enrich_with_odds_api,
    prune_old_odds_cache,
    save_odds_cache,
)
from team_matcher import resolve_team_name
from telegram_notifier import (
    format_ft_settlement_html,
    format_match_alert_html,
    format_stats_report_html,
    send_telegram_message,
)
from tracker_store import (
    build_pending_record,
    compute_live_stats,
    dedupe_and_sort_settled,
    games_date_range_str,
    has_any_over_confirmation,
    rewrite_sorted_csv,
    settle_pending_match,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HISTORY_PATH = os.path.join(BASE_DIR, "data", "team_history_7g.json")
ODDS_CACHE_PATH = os.path.join(BASE_DIR, "data", "daily_odds_cache.json")
PENDING_PATH = os.path.join(BASE_DIR, "data", "pending_matches.json")
SETTLED_PATH = os.path.join(BASE_DIR, "data", "settled_history.json")
LIVE_CSV_PATH = os.path.join(BASE_DIR, "data", "live_backtest_dataset.csv")
SENT_ALERTS_PATH = os.path.join(BASE_DIR, "data", "sent_alerts.json")


def load_json(path: str, default: Dict) -> Dict:
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return default


def save_json(path: str, data: Dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def cleanup_duplicate_history_db(teams_db: Dict[str, Dict]) -> Tuple[int, int]:
    """
    Self-healing one-pass cleanup on team_history_7g.json using strict date+shift dedup.
    Returns (removed_games_count, affected_teams_count).
    """
    removed_games = 0
    affected_teams = 0
    for entry in teams_db.values():
        if not isinstance(entry, dict):
            continue
        raw_games = entry.get("games") or []
        if len(raw_games) < 2:
            continue
        cleaned = merge_and_sort_team_games([], raw_games, max_keep=MAX_HISTORY_GAMES_PER_TEAM)
        diff = len(raw_games) - len(cleaned)
        if diff > 0:
            entry["games"] = cleaned
            removed_games += diff
            affected_teams += 1
    return removed_games, affected_teams


def build_live_pressure_radar_html(
    stats_1h: Dict[str, int],
    lh: int,
    la: int,
    oh: float,
    oa: float,
    open_oh: float = 0.0,
    open_oa: float = 0.0,
    odds_rec: Optional[Dict] = None,
) -> str:
    """
    Builds a Telegram-safe HTML radar block appended to HT alerts:
      - 1H Attacking Pressure Score & Cold-Tempo SOT Guard (SOT <= 2)
      - Favorite 0-SOT Alert
      - Pre-Match Favorite Odds Drift (%)
      - Pre-Match Draw Odds (OddsD) Market Tempo Check (if available)
      - 1-0 Favorite HT Guard (from 20,651-match empirical audit)
    """
    sh_h = int(stats_1h.get("shots_h", 0) or 0)
    sh_a = int(stats_1h.get("shots_a", 0) or 0)
    sot_h = int(stats_1h.get("sot_h", 0) or 0)
    sot_a = int(stats_1h.get("sot_a", 0) or 0)
    cor_h = int(stats_1h.get("corners_h", 0) or 0)
    cor_a = int(stats_1h.get("corners_a", 0) or 0)

    tot_sh = sh_h + sh_a
    tot_sot = sot_h + sot_a
    tot_cor = cor_h + cor_a

    has_clear_fav = (oh > 1.0 and oa > 1.0 and abs(oh - oa) >= 0.02)
    fav_is_home = oh < oa
    fav_odds = min(oh, oa) if (oh > 1.0 and oa > 1.0) else max(oh, oa)
    fav_sot = sot_h if fav_is_home else sot_a

    lines: List[str] = ["\n━━━━━━━━━━━━━━━━━━", "🔎 <b>رادار زنده نیمه اول و بازار (v4.4):</b>"]

    # 1. Live 1H Pressure & Cold-Tempo SOT Guard
    if tot_sh == 0 and tot_sot == 0 and tot_cor == 0:
        lines.append("• 📡 آمار شوت زنده نیمه اول در ESPN برای این لیگ ثبت نشده است.")
    elif tot_sot == 0 and tot_cor == 0 and tot_sh > 0:
        lines.append(f"• 📡 شوت نیمه اول: <code>{sh_h}-{sh_a}</code> (آمار SOT در ESPN ثبت نشده)")
    else:
        pressure_score = round(tot_sot * 2.5 + max(0, tot_sh - tot_sot) * 0.5 + tot_cor * 0.4, 1)
        if tot_sot <= 2:
            lines.append(
                f"• ⚠️ <b>هشدار ریتم سرد نیمه اول</b> | SOT: <code>{sot_h}-{sot_a}</code> (مجموع {tot_sot}) "
                f"| امتیاز فشار: <code>{pressure_score}</code>\n"
                "  ↳ <i>ریسک بالا: بدون تایید فشار زنده بعد از دقیقه ۵۵ ورود نکن!</i>"
            )
        elif tot_sot >= 5 and pressure_score >= 17.0:
            lines.append(
                f"• 🔥 <b>فشار تهاجمی بالا</b> | SOT: <code>{sot_h}-{sot_a}</code> (مجموع {tot_sot}) "
                f"| امتیاز فشار: <code>{pressure_score}</code>"
            )
        else:
            lines.append(
                f"• ✅ <b>ریتم زنده سالم</b> | SOT: <code>{sot_h}-{sot_a}</code> (مجموع {tot_sot}) "
                f"| امتیاز فشار: <code>{pressure_score}</code>"
            )

        if has_clear_fav and fav_odds <= 1.70 and fav_sot == 0:
            lines.append("• 🚨 <b>هشدار ویژه:</b> تیم مدعی در کل نیمه اول <b>۰ شوت در چارچوب</b> داشته است!")

    # 2. Pre-Match Favorite Odds Drift (%)
    open_fav = (open_oh if fav_is_home else open_oa) if has_clear_fav else min(open_oh or oh, open_oa or oa)
    if open_fav > 1.01 and fav_odds > 1.01:
        drift_pct = ((fav_odds - open_fav) / open_fav) * 100.0
        if drift_pct >= 4.5:
            lines.append(
                f"• ⚠️ <b>رشد ضریب مدعی:</b> <code>{open_fav:.2f} → {fav_odds:.2f}</code> "
                f"(<code>{drift_pct:+.1f}%</code> | افت اعتماد بازار پیش از بازی)"
            )
        elif drift_pct <= -4.5:
            lines.append(
                f"• 📉 <b>ریزش ضریب مدعی:</b> <code>{open_fav:.2f} → {fav_odds:.2f}</code> "
                f"(<code>{drift_pct:+.1f}%</code> | حمایت بازار از مدعی)"
            )
        else:
            lines.append(
                f"• ↔️ <b>ثبات ضریب مدعی:</b> <code>{open_fav:.2f} → {fav_odds:.2f}</code> "
                f"(<code>{drift_pct:+.1f}%</code>)"
            )

    # 3. Pre-Match Draw Odds (OddsD) Check — 12% gap in 20,651-match audit
    od = 0.0
    if isinstance(odds_rec, dict):
        for k in ("od", "draw", "odds_d", "closing_od"):
            try:
                val = float(odds_rec.get(k) or 0.0)
                if val > 1.01:
                    od = val
                    break
            except (ValueError, TypeError):
                continue
    if od > 1.01:
        if od <= 3.10:
            lines.append(f"• ⚠️ <b>ضریب مساوی قفل:</b> <code>{od:.2f}</code> (ریسک نیمه دوم بسته)")
        elif od >= 4.20:
            lines.append(f"• 🟢 <b>ضریب مساوی باز:</b> <code>{od:.2f}</code> (بازی پرموقعیت)")
        else:
            lines.append(f"• ⚖️ ضریب مساوی پیش‌بازی: <code>{od:.2f}</code>")

    # 4. Empirical 20,651-Match Guard: Strong Favorite Leading 1-0 at HT
    fav_leading_1_0 = (
        has_clear_fav
        and fav_odds <= 1.65
        and (lh + la == 1)
        and ((fav_is_home and lh == 1) or ((not fav_is_home) and la == 1))
    )
    if fav_leading_1_0:
        lines.append("• 🟡 <b>نکته دیتای ۲۰هزاربازی:</b> مدعی ۱-۰ جلوست (احتمال مدیریت بازی؛ فشار دقیقه ۵۵ چک شود)")

    return "\n".join(lines)


def should_send_ht_alert(res: AnalysisOutput, alert_level: str) -> bool:
    """Decides whether a Halftime match triggers a Telegram HT entry alert."""
    lvl = (alert_level or DEFAULT_ALERT_LEVEL).strip().lower()
    if res.is_titanium or res.o15_diamond:
        return True
    if res.is_red_shield:
        return False
    if lvl == "titanium_only":
        return False
    if lvl == "strong":
        return res.is_dual_green or res.sh_tier == "SUPER_GOLD" or res.gr_tier == "SUPER_GOLD"
    # Default "all": Every confirmed Over light (Titanium, Dual Green, Super Gold, Gold, Entry)
    return has_any_over_confirmation(res)


def should_send_ft_notification(settled_rec: Dict, ft_notify_level: str) -> bool:
    """Decides whether a finished (FT) match sends a Telegram Settlement + Win-Rate card."""
    lvl = (ft_notify_level or DEFAULT_FT_NOTIFY_LEVEL).strip().lower()
    if lvl == "all_matches":
        return True
    if lvl == "alerted_only":
        return bool(settled_rec.get("was_alerted"))
    # Default "all_confirmed": EVERY Over-confirmed light (Titanium, Dual Green, Super Gold, Gold, Entry)!
    return bool(settled_rec.get("has_over_confirm")) or bool(settled_rec.get("was_alerted"))


def _infer_domestic_slug(team_entry: Optional[Dict]) -> Optional[str]:
    if not team_entry:
        return None
    lg_str = str(team_entry.get("league", ""))
    prefix = lg_str.split("_")[0].upper() if lg_str else ""
    return LEAGUE_CODE_TO_ESPN_SLUG.get(prefix)


def _days_since_iso_date(date_iso: str, ref_dt: dt.datetime) -> Optional[int]:
    if not date_iso or len(str(date_iso)) < 10:
        return None
    try:
        d = dt.date.fromisoformat(str(date_iso)[:10])
        return (ref_dt.date() - d).days
    except ValueError:
        return None


def _hours_since_iso_utc(ts_iso: str, ref_dt: dt.datetime) -> Optional[float]:
    if not ts_iso:
        return None
    try:
        s = str(ts_iso).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        parsed = dt.datetime.fromisoformat(s)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return (ref_dt - parsed.astimezone(dt.timezone.utc)).total_seconds() / 3600.0
    except Exception:
        return None


def get_fresh_overall_team_history(
    teams_db: Dict[str, Dict],
    raw_team_name: str,
    team_id: str,
    current_league_slug: str,
    current_league_code: str,
    is_cup_match: bool,
    now_utc: dt.datetime,
    espn_fetcher=None,
) -> Tuple[str, List[GameRecord], List[Dict], bool, str]:
    """
    Bulletproof Always-Fresh Overall 7G History Resolver:
      1. Finds canonical team entry & domestic league slug (so UCL/UEL teams ALWAYS include league matches!).
      2. Checks if local cache is stale (last ESPN sync > 18h ago OR latest game > 2 days ago OR < 7 games
         OR cup-only sparse history). If stale, fetches live overall schedule from FREE ESPN (`all` + domestic).
      3. Strictly merges & sorts chronologically with date+shift dedup (zero duplicate games!).
      4. Enforces Anti-Stale Guard: NEVER uses 1-month-old CSV fallback if ESPN couldn't verify recent games!
      5. Enforces Anti-Cup-Only Guard: For UCL/UEL/UECL, rejects cup-only history without domestic matches!
    Returns (canon_name, game_records_chron, raw_dicts_chron, db_updated, reject_reason_or_empty).
    """
    matched = resolve_team_name(raw_team_name, teams_db.keys())
    canon = matched or raw_team_name
    entry = teams_db.get(canon) or {}
    raw_existing = entry.get("games") or []
    local_raw = merge_and_sort_team_games([], raw_existing, max_keep=MAX_HISTORY_GAMES_PER_TEAM)
    domestic_slug = _infer_domestic_slug(entry)

    db_updated = False
    if entry and len(local_raw) < len(raw_existing):
        entry["games"] = local_raw
        db_updated = True

    latest_age_days = _days_since_iso_date(local_raw[-1]["date"], now_utc) if local_raw else None
    sync_age_hours = _hours_since_iso_utc(entry.get("last_espn_sync_utc", ""), now_utc)

    need_refresh = (
        len(local_raw) < 7
        or latest_age_days is None
        or latest_age_days >= 2
        or sync_age_hours is None
        or sync_age_hours >= ESPN_RESYNC_TTL_HOURS
        or (is_cup_match and is_cup_only_sparse_history(local_raw, current_league_slug))
    )

    espn_synced_ok = (sync_age_hours is not None and sync_age_hours < ESPN_RESYNC_TTL_HOURS)
    fetcher = espn_fetcher or fetch_team_overall_recent_games_espn

    if need_refresh and team_id:
        fetched_raw, ok = fetcher(
            current_league_slug=current_league_slug,
            team_id=team_id,
            domestic_slug=domestic_slug,
            is_cup_match=is_cup_match,
            max_games=MAX_HISTORY_GAMES_PER_TEAM,
        )
        if ok:
            espn_synced_ok = True
            today_str = now_utc.strftime("%Y-%m-%d")
            clean_fetched = [g for g in fetched_raw if str(g.get("date", ""))[:10] < today_str]
            merged = merge_and_sort_team_games(local_raw, clean_fetched, max_keep=MAX_HISTORY_GAMES_PER_TEAM)
            target = teams_db.setdefault(canon, {"league": f"{current_league_code}_2026", "games": []})
            target["games"] = merged
            target["last_espn_sync_utc"] = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
            local_raw = merged
            db_updated = True

    # Guard 1: Minimum 5 games required (7G unlocks GRT Titanium)
    if len(local_raw) < 5:
        return canon, [], local_raw, db_updated, f"LOW_HIST({len(local_raw)}G)"

    # Guard 2: Anti-Stale CSV Protection (NEVER evaluate with 1-month-old stale CSV!)
    new_age = _days_since_iso_date(local_raw[-1]["date"], now_utc)
    if new_age is None or new_age < 0:
        return canon, [], local_raw, db_updated, "INVALID_DATE"
    if (not espn_synced_ok) and new_age > MAX_UNSYNCED_G1_STALE_DAYS:
        return canon, [], local_raw, db_updated, f"STALE_UNSYNCED_CSV({new_age}d)"
    if new_age > MAX_ABSOLUTE_G1_AGE_DAYS:
        return canon, [], local_raw, db_updated, f"STALE_HISTORY({new_age}d)"

    # Guard 3: Anti-Cup-Only Protection (UCL/UEL MUST use overall team games, NOT UCL-only!)
    if is_cup_match and is_cup_only_sparse_history(local_raw, current_league_slug):
        return canon, [], local_raw, db_updated, "CUP_ONLY_HISTORY"

    records = [GameRecord.from_dict(g) for g in local_raw]
    return canon, records, local_raw, db_updated, ""


def append_finished_match_to_db(
    teams_db: Dict[str, Dict],
    league_code: str,
    event_id: str,
    match_date: str,
    kickoff_utc: str,
    home_raw: str,
    away_raw: str,
    lh: int,
    la: int,
    fth: int,
    fta: int,
    oh: float = 0.0,
    oa: float = 0.0,
) -> int:
    h_canon = resolve_team_name(home_raw, teams_db.keys()) or home_raw
    a_canon = resolve_team_name(away_raw, teams_db.keys()) or away_raw
    mid = f"espn_{league_code}_{event_id}"
    added = 0

    for team_key, opp_key, is_h, hts, htc, fts, ftc, own_o in [
        (h_canon, a_canon, True, lh, la, fth, fta, oh),
        (a_canon, h_canon, False, la, lh, fta, fth, oa),
    ]:
        entry = teams_db.setdefault(team_key, {"league": f"{league_code}_2026", "games": []})
        prev_games = entry.get("games") or []
        prev_len = len(prev_games)
        new_item = {
            "id": mid,
            "date": match_date[:10],
            "kickoff_utc": kickoff_utc or f"{match_date[:10]}T00:00:00Z",
            "comp": league_code,
            "opp": opp_key,
            "is_home": is_h,
            "hts": hts,
            "htc": htc,
            "fts": fts,
            "ftc": ftc,
            "own_odds": own_o,
            "cor_ft": 0,
        }
        merged = merge_and_sort_team_games(prev_games, [new_item], max_keep=MAX_HISTORY_GAMES_PER_TEAM)
        entry["games"] = merged
        if len(merged) > prev_len or any(g.get("id") == mid for g in merged):
            added += 1
    return added


def run_test_mode(bot_token: str, chat_id: str, odds_api_key: str) -> None:
    teams_db = load_json(HISTORY_PATH, {"teams": {}}).get("teams", {})
    odds_cache = load_json(ODDS_CACHE_PATH, {"leagues": {}})
    pending = load_json(PENDING_PATH, {"pending": {}}).get("pending", {})
    settled = load_json(SETTLED_PATH, {"settled": []}).get("settled", [])
    locked_cnt = sum(len(v) for v in (odds_cache.get("leagues") or {}).values() if isinstance(v, dict))
    now_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    odds_mode = "ESPN رایگان + Sharp API (تکمیلی)" if odds_api_key else "۱۰۰٪ رایگان ESPN (بدون نیاز به کلید API)"

    msg = (
        f"🤖 <b>ایجنت هوشمند ۲۴ ساعته HEAD COACH v46.2 Pro (نسخه v4.4 — {len(TRACKED_LEAGUES)} لیگ جهانی بدون نیاز به API) فعال است!</b>\n"
        f"🕒 زمان سرور: <code>{now_utc}</code>\n"
        f"🏟 پوشش ۲۴ ساعته: <b>{len(TRACKED_LEAGUES)}</b> لیگ معتبر مردان (اروپا + UCL/UEL/UECL + آسیا/چین/عربستان + آمریکا/استرالیا)\n"
        f"💹 منبع ضرایب پیش‌بازی: <b>{odds_mode}</b> (قفل‌شده: {locked_cnt} بازی)\n"
        f"📚 بانک تیم‌ها (۷ بازی کلی ضدتکرار): <b>{len(teams_db)}</b> تیم + محافظ ضد دیتای کهنه\n"
        "🔎 رادار زنده نیمه اول (SOT + امتیاز فشار + حرکت ضریب مدعی): <b>فعال</b>\n"
        f"📡 پیگیری تمام چراغ‌ها تا FT: <b>{len(pending)}</b> در جریان | <b>{len(settled)}</b> تسویه‌شده در CSV\n\n"
        "✅ تمامی چراغ‌های ورود Over گل (<b>Titanium، Dual Green، Super Gold، Gold و Entry</b>) در نیمه اول ارسال و در پایان بازی (FT) همراه با کارنامه وین‌ریت هر چراغ تسویه می‌شوند."
    )
    ok = send_telegram_message(bot_token, chat_id, msg)
    print(f"[TEST MODE] Sent ping -> ok={ok}")


def run_stats_mode(bot_token: str, chat_id: str) -> None:
    teams_db = load_json(HISTORY_PATH, {"teams": {}}).get("teams", {})
    pending = load_json(PENDING_PATH, {"pending": {}}).get("pending", {})
    settled = load_json(SETTLED_PATH, {"settled": []}).get("settled", [])
    stats = compute_live_stats(settled)
    msg = format_stats_report_html(stats, len(teams_db), len(pending))
    ok = send_telegram_message(bot_token, chat_id, msg)
    print(f"[STATS MODE] Sent full breakdown ({len(settled)} settled) -> ok={ok}")


def run_demo_mode(bot_token: str, chat_id: str) -> None:
    """Sends BOTH a Demo HT Alert card (with v4.4 Live Radar) AND a Demo FT Multi-Light Settlement card!"""
    now = dt.datetime.now(dt.timezone.utc)
    h_games = [
        GameRecord(1, 0, 3, 1, 1.35), GameRecord(2, 0, 4, 1, 1.25),
        GameRecord(1, 1, 3, 1, 1.30), GameRecord(2, 0, 3, 1, 1.28),
        GameRecord(1, 0, 4, 0, 1.22), GameRecord(2, 1, 3, 1, 1.32),
        GameRecord(2, 0, 4, 1, 1.18),
    ]
    a_games = [
        GameRecord(1, 1, 1, 3, 4.20), GameRecord(0, 1, 1, 3, 4.50),
        GameRecord(1, 1, 2, 2, 3.80), GameRecord(0, 2, 0, 3, 5.10),
        GameRecord(0, 1, 1, 3, 4.60), GameRecord(1, 2, 1, 3, 4.90),
        GameRecord(0, 2, 0, 4, 5.50),
    ]
    demo_stats_1h = {"shots_h": 12, "shots_a": 3, "sot_h": 6, "sot_a": 1, "corners_h": 5, "corners_a": 1}
    res = analyze_halftime(
        home_name="Bayern Munich", away_name="Bochum", lh=1, la=1, oh=1.16, oa=14.50,
        home_history_chron=h_games, away_history_chron=a_games,
        shots_h=12, shots_a=3, sot_h=6, sot_a=1, corners_h=5, corners_a=1,
    )
    assert res is not None
    ht_html = format_match_alert_html(
        res, "بوندس‌لیگا آلمان", clock_str="HT",
        home_7g_range="2026-11-22..2026-12-13 (7G)",
        away_7g_range="2026-11-21..2026-12-13 (7G)",
        is_demo=True,
    )
    ht_html += build_live_pressure_radar_html(
        stats_1h=demo_stats_1h, lh=1, la=1, oh=1.16, oa=14.50,
        open_oh=1.22, open_oa=12.00, odds_rec={"od": 7.50},
    )
    ok1 = send_telegram_message(bot_token, chat_id, ht_html)

    demo_prec = build_pending_record(
        event_id="demo_01", league_code="D1", league_name_fa="بوندس‌لیگا آلمان",
        espn_slug="ger.1", kickoff_utc=now.strftime("%Y-%m-%dT19:30:00Z"),
        res=res, was_alerted_ht=True, home_hist_chron=h_games, away_hist_chron=a_games,
        home_raw_chron=[], away_raw_chron=[], odds_source="espn_free_prematch", now_utc=now,
    )
    demo_settled = settle_pending_match(demo_prec, fth=3, fta=1, settled_utc=now)
    demo_stats = compute_live_stats([demo_settled])
    ft_html = format_ft_settlement_html(demo_settled, demo_stats, is_demo=True)
    ok2 = send_telegram_message(bot_token, chat_id, ft_html)
    print(f"[DEMO MODE] Sent HT={ok1} & FT={ok2}")


def run_scout_24_7_mode(
    bot_token: str,
    chat_id: str,
    odds_api_key: str,
    alert_level: str,
    ft_notify_level: str,
) -> None:
    now_utc = dt.datetime.now(dt.timezone.utc)
    today_iso = now_utc.strftime("%Y-%m-%d")
    today_espn = now_utc.strftime("%Y%m%d")

    history_doc = load_json(HISTORY_PATH, {"meta": {}, "teams": {}})
    teams_db: Dict[str, Dict] = history_doc.setdefault("teams", {})
    odds_cache = load_odds_cache(ODDS_CACHE_PATH, today_iso)
    prune_old_odds_cache(odds_cache, now_utc)
    pending_doc = load_json(PENDING_PATH, {"pending": {}})
    pending_map: Dict[str, Dict] = pending_doc.setdefault("pending", {})
    settled_doc = load_json(SETTLED_PATH, {"settled": []})
    settled_list: List[Dict] = dedupe_and_sort_settled(settled_doc.get("settled") or [])
    sent_doc = load_json(SENT_ALERTS_PATH, {"sent": {}})
    sent_map: Dict[str, str] = sent_doc.get("sent") or {}

    cutoff_iso = (now_utc - dt.timedelta(days=7)).strftime("%Y-%m-%d")
    sent_map = {k: v for k, v in sent_map.items() if str(v) >= cutoff_iso}

    odds_dirty = False
    hist_dirty = False
    pending_dirty = False
    settled_dirty = False
    sent_dirty = False

    # Self-heal any legacy duplicate entries already inside team_history_7g.json
    rem_dups, aff_teams = cleanup_duplicate_history_db(teams_db)
    if rem_dups > 0:
        hist_dirty = True
        print(f"[7G CLEANUP] Removed {rem_dups} duplicate game records across {aff_teams} teams.")

    ht_candidates: List[LiveMatchEvent] = []
    finished_by_key: Dict[str, LiveMatchEvent] = {}
    total_scanned = 0
    locked_new_odds = 0

    print(
        f"[SCOUT v4.4] Tick {now_utc.strftime('%Y-%m-%d %H:%M UTC')} | "
        f"HT_Level={alert_level} | FT_Level={ft_notify_level} | PendingFT={len(pending_map)} | SettledCSV={len(settled_list)}"
    )

    # === TASK 1: FREE ESPN SCOREBOARD SCAN + PRE-MATCH ODDS LOCK ===
    for lg in TRACKED_LEAGUES:
        events = fetch_league_scoreboard(lg, date_yyyymmdd=today_espn)
        if not events:
            continue
        total_scanned += len(events)

        has_upcoming = any(ev.is_upcoming for ev in events)
        if has_upcoming and odds_api_key and lg.odds_api_key:
            if maybe_enrich_with_odds_api(lg.code, lg.odds_api_key, odds_api_key, odds_cache):
                odds_dirty = True

        lg_odds_bucket = (odds_cache.get("leagues") or {}).get(lg.code, {})

        for ev in events:
            mkey = f"{lg.code}_{ev.event_id}"

            if ev.is_upcoming:
                # Continuously refresh PRE-MATCH odds right up until 2 mins before kickoff (true Closing Line!)
                # Captures post-lineup moves (30-60 mins before kickoff) while strictly blocking live odds!
                existing_rec = lookup_match_odds_detail(ev.home_name, ev.away_name, lg_odds_bucket, event_id=ev.event_id)
                odds_triple = ev.espn_odds_1x2  # Free directly from scoreboard (0 extra requests!)

                ko_dt = None
                try:
                    ko_dt = dt.datetime.fromisoformat(ev.kickoff_utc.replace("Z", "+00:00"))
                except Exception:
                    ko_dt = None

                # If scoreboard lacked odds, check ESPN summary `pickcenter`:
                # 1) First time within 6h of kickoff, AND
                # 2) Final Closing-Line refresh inside the last 40 mins before kickoff (post-lineup!)
                if (not odds_triple) and ko_dt:
                    mins_to_ko = (ko_dt - now_utc).total_seconds() / 60.0
                    in_closing_window = 2.0 <= mins_to_ko <= 40.0
                    in_early_window = 40.0 < mins_to_ko <= 360.0
                    last_cap_age = _hours_since_iso_utc((existing_rec or {}).get("captured_utc", ""), now_utc)
                    need_pickcenter = (
                        (existing_rec is None and (in_early_window or in_closing_window))
                        or (in_closing_window and (last_cap_age is None or last_cap_age >= 0.25))
                    )
                    if need_pickcenter:
                        odds_triple = fetch_event_prematch_odds_espn(lg.espn_slug, ev.event_id)

                if lock_espn_prematch_odds(
                    lg.code, ev.event_id, ev.home_name, ev.away_name,
                    ev.kickoff_utc, odds_triple, odds_cache, now_utc=now_utc
                ):
                    odds_dirty = True
                    locked_new_odds += 1
                    lg_odds_bucket = odds_cache["leagues"].get(lg.code, {})

            if ev.is_halftime_window and mkey not in pending_map and mkey not in sent_map:
                ht_candidates.append(ev)
            elif ev.is_finished:
                finished_by_key[mkey] = ev

    # === TASK 2: FULL-TIME AUTO-SETTLEMENT + ALL-LIGHTS WIN-RATE + SORTED CSV ===
    settled_now = 0
    for pkey in list(pending_map.keys()):
        prec = pending_map[pkey]
        fth = fta = None
        is_fin = False

        if pkey in finished_by_key:
            fev = finished_by_key[pkey]
            fth, fta, is_fin = fev.fth, fev.fta, True
        else:
            try:
                ev_dt = dt.datetime.fromisoformat(prec["evaluated_utc"].replace("Z", "+00:00"))
            except Exception:
                ev_dt = now_utc - dt.timedelta(hours=2)
            age_mins = (now_utc - ev_dt).total_seconds() / 60.0
            if age_mins >= 60:
                res_ft = fetch_event_final_score(prec["espn_slug"], prec["event_id"])
                if res_ft and res_ft[2]:
                    fth, fta, is_fin = res_ft[0], res_ft[1], True
            if (not is_fin) and age_mins > 720:
                del pending_map[pkey]
                pending_dirty = True
                continue

        if is_fin and fth is not None and fta is not None:
            settled_rec = settle_pending_match(prec, fth, fta, now_utc)
            settled_list.append(settled_rec)
            settled_list = dedupe_and_sort_settled(settled_list)

            # Update both teams' unified all-comp 7G history immediately!
            append_finished_match_to_db(
                teams_db=teams_db,
                league_code=prec["league_code"],
                event_id=prec["event_id"],
                match_date=prec["date_utc"],
                kickoff_utc=prec.get("kickoff_utc", ""),
                home_raw=prec["home_name"],
                away_raw=prec["away_name"],
                lh=prec["lh"],
                la=prec["la"],
                fth=fth,
                fta=fta,
                oh=prec["oh"],
                oa=prec["oa"],
            )
            hist_dirty = True

            del pending_map[pkey]
            pending_dirty = True
            settled_dirty = True
            settled_now += 1

            print(
                f"  [SETTLED FT] {prec['league_code']} {prec['home_name']} {fth}-{fta} {prec['away_name']} "
                f"(HT {prec['lh']}-{prec['la']}, +{settled_rec['g2h']} 2H) -> "
                f"{'WIN' if settled_rec['o05_win'] else 'LOSS'} | Light={prec['signal_grade']} "
                f"(SH:{prec['sh_tier']} / 7G:{prec['gr_tier']})"
            )

            # Send polished FT Settlement + Multi-Light Win-Rate Card for EVERY Over-confirmed match!
            if should_send_ft_notification(settled_rec, ft_notify_level):
                live_stats = compute_live_stats(settled_list)
                ft_html = format_ft_settlement_html(settled_rec, live_stats)
                send_telegram_message(bot_token, chat_id, ft_html)

    # === TASK 3: ZERO-IDLE SHORT-CIRCUIT ===
    if not ht_candidates:
        if odds_dirty:
            save_odds_cache(ODDS_CACHE_PATH, odds_cache)
        if hist_dirty:
            history_doc.setdefault("meta", {})["updated_utc"] = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
            history_doc["meta"]["teams_count"] = len(teams_db)
            save_json(HISTORY_PATH, history_doc)
        if pending_dirty:
            save_json(PENDING_PATH, pending_doc)
        if settled_dirty:
            settled_doc["settled"] = settled_list
            save_json(SETTLED_PATH, settled_doc)
            rewrite_sorted_csv(LIVE_CSV_PATH, settled_list)
        print(
            f"[IDLE EXIT] Scanned={total_scanned} | NewPreMatchOdds={locked_new_odds} "
            f"| SettledFT={settled_now} | ActiveHT=0 -> exiting cleanly."
        )
        return

    # === TASK 4: EVALUATE LIVE HALFTIME MATCHES (FRESH ALL-COMP 7G + ZERO STALE CSV!) ===
    alerts_sent = 0
    evaluated_cnt = 0

    for ev in ht_candidates:
        lg = ev.league
        mkey = f"{lg.code}_{ev.event_id}"
        lg_odds = (odds_cache.get("leagues") or {}).get(lg.code, {})
        odds_rec = lookup_match_odds_detail(ev.home_name, ev.away_name, lg_odds, event_id=ev.event_id)
        if not odds_rec:
            print(f"  [SKIP NO PREMATCH ODDS] {lg.code} {ev.home_name} {ev.lh}-{ev.la} {ev.away_name} -> next")
            continue
        oh, oa = float(odds_rec["oh"]), float(odds_rec["oa"])
        open_oh = float(odds_rec.get("opening_oh", oh))
        open_oa = float(odds_rec.get("opening_oa", oa))
        odds_src = str(odds_rec.get("source", "espn_closing_prematch"))

        # Always-Fresh Overall 7G History (All Competitions — NEVER UCL-only, NEVER 1-month stale CSV!)
        h_canon, h_hist, h_raw, h_upd, h_rej = get_fresh_overall_team_history(
            teams_db, ev.home_name, ev.home_team_id, lg.espn_slug, lg.code, lg.is_cup, now_utc
        )
        a_canon, a_hist, a_raw, a_upd, a_rej = get_fresh_overall_team_history(
            teams_db, ev.away_name, ev.away_team_id, lg.espn_slug, lg.code, lg.is_cup, now_utc
        )
        if h_upd or a_upd:
            hist_dirty = True

        if h_rej or a_rej:
            print(
                f"  [SKIP FRESHNESS] {lg.code} {ev.home_name}({h_rej or 'OK'}) vs "
                f"{ev.away_name}({a_rej or 'OK'}) -> next"
            )
            continue

        stats_1h = fetch_event_live_stats(lg.espn_slug, ev.event_id)

        res = analyze_halftime(
            home_name=ev.home_name,
            away_name=ev.away_name,
            lh=ev.lh,
            la=ev.la,
            oh=oh,
            oa=oa,
            home_history_chron=h_hist,
            away_history_chron=a_hist,
            shots_h=stats_1h["shots_h"],
            shots_a=stats_1h["shots_a"],
            sot_h=stats_1h["sot_h"],
            sot_a=stats_1h["sot_a"],
            corners_h=stats_1h["corners_h"],
            corners_a=stats_1h["corners_a"],
            red_h=ev.red_h,
            red_a=ev.red_a,
        )
        if res is None:
            continue

        evaluated_cnt += 1
        alert_now = should_send_ht_alert(res, alert_level)

        print(
            f"  [EVAL HT] {lg.code} {ev.home_name} {ev.lh}-{ev.la} {ev.away_name} "
            f"(PreMatch {oh}/{oa}) -> Light={res.signal_grade} SH={res.sh_tier} 7G={res.gr_tier} "
            f"DG={res.dg_rules} GRT={res.grt_rules} T={res.red_shields} "
            f"| SOT={stats_1h['sot_h']}-{stats_1h['sot_a']}"
        )

        # Register EVERY evaluated HT match in pending_matches.json so FT settlement & CSV are 100% complete!
        pending_map[mkey] = build_pending_record(
            event_id=ev.event_id,
            league_code=lg.code,
            league_name_fa=lg.name_fa,
            espn_slug=lg.espn_slug,
            kickoff_utc=ev.kickoff_utc,
            res=res,
            was_alerted_ht=alert_now,
            home_hist_chron=h_hist,
            away_hist_chron=a_hist,
            home_raw_chron=h_raw,
            away_raw_chron=a_raw,
            odds_source=odds_src,
            now_utc=now_utc,
        )
        pending_dirty = True

        if alert_now:
            html_msg = format_match_alert_html(
                res,
                lg.name_fa,
                clock_str=ev.display_clock,
                odds_source=odds_src,
                home_7g_range=games_date_range_str(h_raw),
                away_7g_range=games_date_range_str(a_raw),
                opening_oh=open_oh,
                opening_oa=open_oa,
            )
            html_msg += build_live_pressure_radar_html(
                stats_1h=stats_1h,
                lh=ev.lh,
                la=ev.la,
                oh=oh,
                oa=oa,
                open_oh=open_oh,
                open_oa=open_oa,
                odds_rec=odds_rec,
            )
            sent_ok = send_telegram_message(bot_token, chat_id, html_msg)
            if sent_ok or not bot_token:
                sent_map[mkey] = today_iso
                sent_dirty = True
                alerts_sent += 1

    # Persist all state files cleanly (CSV strictly rewritten in chronological order!)
    if odds_dirty:
        save_odds_cache(ODDS_CACHE_PATH, odds_cache)
    if hist_dirty:
        history_doc.setdefault("meta", {})["updated_utc"] = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        history_doc["meta"]["teams_count"] = len(teams_db)
        save_json(HISTORY_PATH, history_doc)
    if pending_dirty:
        save_json(PENDING_PATH, pending_doc)
    if settled_dirty:
        settled_doc["settled"] = settled_list
        save_json(SETTLED_PATH, settled_doc)
        rewrite_sorted_csv(LIVE_CSV_PATH, settled_list)
    if sent_dirty:
        save_json(SENT_ALERTS_PATH, {"sent": sent_map})

    print(
        f"[SCOUT v4.4 DONE] Scanned={total_scanned} | NewOdds={locked_new_odds} | "
        f"EvaluatedHT={evaluated_cnt} | AlertsSent={alerts_sent} | SettledFT={settled_now}"
    )


def run_sync_mode() -> None:
    """Syncs finished matches from last 3 days across all tracked leagues into strictly sorted team_history_7g.json."""
    now_utc = dt.datetime.now(dt.timezone.utc)
    dates_to_check = [
        (now_utc - dt.timedelta(days=2)).strftime("%Y%m%d"),
        (now_utc - dt.timedelta(days=1)).strftime("%Y%m%d"),
        now_utc.strftime("%Y%m%d"),
    ]
    history_doc = load_json(HISTORY_PATH, {"meta": {}, "teams": {}})
    teams_db: Dict[str, Dict] = history_doc.setdefault("teams", {})
    odds_cache = load_json(ODDS_CACHE_PATH, {"leagues": {}})
    added = 0

    rem_dups, aff_teams = cleanup_duplicate_history_db(teams_db)
    if rem_dups > 0:
        print(f"[7G CLEANUP] Removed {rem_dups} duplicate game records across {aff_teams} teams.")

    for lg in TRACKED_LEAGUES:
        lg_odds = (odds_cache.get("leagues") or {}).get(lg.code, {})
        for d_str in dates_to_check:
            for ev in fetch_league_scoreboard(lg, date_yyyymmdd=d_str):
                if not ev.is_finished:
                    continue
                match_date = (
                    ev.kickoff_utc[:10]
                    if len(ev.kickoff_utc) >= 10
                    else f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:]}"
                )
                found = lookup_match_odds(ev.home_name, ev.away_name, lg_odds, event_id=ev.event_id)
                oh, oa = (found[0], found[1]) if found else (0.0, 0.0)
                added += append_finished_match_to_db(
                    teams_db, lg.code, ev.event_id, match_date, ev.kickoff_utc,
                    ev.home_name, ev.away_name, ev.lh, ev.la, ev.fth, ev.fta, oh, oa
                )

    history_doc.setdefault("meta", {})["updated_utc"] = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    history_doc["meta"]["teams_count"] = len(teams_db)
    save_json(HISTORY_PATH, history_doc)
    print(f"[SYNC DONE] Processed {added} all-comp finished team records | Total teams={len(teams_db)}")


def main() -> int:
    parser = argparse.ArgumentParser(description="HEAD COACH v46.2 Pro 24/7 Full-Tracker Scout v4.4")
    parser.add_argument("--mode", choices=["scout", "sync", "stats", "test", "demo"], default="scout")
    args = parser.parse_args()

    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    odds_api_key = os.environ.get("ODDS_API_KEY", "").strip()
    alert_level = os.environ.get("ALERT_LEVEL", DEFAULT_ALERT_LEVEL).strip() or DEFAULT_ALERT_LEVEL
    ft_notify_level = os.environ.get("FT_NOTIFY_LEVEL", DEFAULT_FT_NOTIFY_LEVEL).strip() or DEFAULT_FT_NOTIFY_LEVEL

    if args.mode == "test":
        run_test_mode(bot_token, chat_id, odds_api_key)
    elif args.mode == "demo":
        run_demo_mode(bot_token, chat_id)
    elif args.mode == "stats":
        run_stats_mode(bot_token, chat_id)
    elif args.mode == "sync":
        run_sync_mode()
    else:
        run_scout_24_7_mode(bot_token, chat_id, odds_api_key, alert_level, ft_notify_level)
    return 0


if __name__ == "__main__":
    sys.exit(main())
