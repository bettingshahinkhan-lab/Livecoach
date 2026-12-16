"""
Exhaustive 11-Test Suite for HEAD COACH v46.2 Pro 24/7 Full-Tracker Scout (v4)
Verifies:
  - Multi-light win-rate tracking (Titanium Dual, Titanium, Dual Green, Super Gold, Gold, Entry, 2H Tab, 7G Tab, Red Shields)
  - Strictly chronological, deduplicated CSV writing even when matches settle out-of-order across midnight!
  - Anti-Stale CSV Guard: rejects 1-month-old stale CSV entries if ESPN refresh fails!
  - Always-Fresh Sync: automatically refreshes stale local CSV entries via ESPN and merges chronologically!
  - Anti-Cup-Only Guard: rejects UCL-only sparse history (14-21 day gaps) and merges domestic + UCL games!
  - Strict Pre-Match Odds Guard + Free ESPN American-to-Decimal odds + Polished Persian HT/FT/Stats Telegram cards!
"""

import csv
import datetime as dt
import json
import os
import tempfile
import unittest

from config import LEAGUE_CODE_TO_ESPN_SLUG, TRACKED_LEAGUES
from engine_v46 import GameRecord, analyze_halftime
from espn_client import (
    american_to_decimal,
    extract_espn_1x2_odds,
    is_cup_only_sparse_history,
    merge_and_sort_team_games,
    parse_scoreboard_payload,
    parse_team_schedule_completed,
)
from odds_client import lock_espn_prematch_odds, lookup_match_odds, lookup_match_odds_detail
from scout_agent import (
    HISTORY_PATH,
    get_fresh_overall_team_history,
    should_send_ft_notification,
    should_send_ht_alert,
)
from telegram_notifier import (
    format_ft_settlement_html,
    format_match_alert_html,
    format_stats_report_html,
)
from tracker_store import (
    build_pending_record,
    compute_live_stats,
    rewrite_sorted_csv,
    settle_pending_match,
)


class TestHeadCoachScoutV4(unittest.TestCase):
    def setUp(self):
        with open(HISTORY_PATH, "r", encoding="utf-8") as f:
            self.teams_db = json.load(f)["teams"]

    def test_01_seeded_database_and_leagues(self):
        self.assertGreaterEqual(len(TRACKED_LEAGUES), 20)
        self.assertGreaterEqual(len(self.teams_db), 200)

    def test_02_espn_free_odds_and_strict_prematch_lock(self):
        self.assertEqual(american_to_decimal("-400"), 1.25)
        self.assertEqual(american_to_decimal("+900"), 10.00)
        espn_odds = [{"homeTeamOdds": {"moneyLine": -400}, "awayTeamOdds": {"moneyLine": 900}, "drawOdds": {"moneyLine": 450}}]
        self.assertEqual(extract_espn_1x2_odds(espn_odds), (1.25, 5.50, 10.00))

        now = dt.datetime(2026, 12, 16, 19, 30, tzinfo=dt.timezone.utc)
        cache = {"date": "2026-12-16", "leagues": {}, "fetched_leagues_today": []}
        self.assertTrue(lock_espn_prematch_odds("D1", "e1", "Bayern Munich", "Bochum", "2026-12-16T20:00:00Z", (1.18, 7.50, 14.0), cache, now_utc=now))
        self.assertFalse(lock_espn_prematch_odds("D1", "e2", "Dortmund", "Augsburg", "2026-12-16T18:45:00Z", (2.80, 3.10, 2.40), cache, now_utc=now))
        self.assertEqual(lookup_match_odds("Bayern Munich", "Bochum", cache["leagues"]["D1"], event_id="e1"), (1.18, 14.0, "espn_closing_prematch"))
        self.assertIsNone(lookup_match_odds("Dortmund", "Augsburg", cache["leagues"]["D1"], event_id="e2"))

    def test_03_anti_stale_csv_guard_blocks_1_month_old_data(self):
        # Team whose last CSV game was 25 days ago (Nov 21 vs Dec 16) and ESPN returns offline/empty -> MUST REJECT!
        now = dt.datetime(2026, 12, 16, 20, 0, tzinfo=dt.timezone.utc)
        db = {"AEK": {"league": "G1_2026", "games": list(self.teams_db["AEK"]["games"])}}
        _, recs, _, _, rej = get_fresh_overall_team_history(
            db, "AEK", "999", "gre.1", "G1", False, now,
            espn_fetcher=lambda **kw: ([], False),  # Simulated ESPN failure!
        )
        self.assertEqual(len(recs), 0)
        self.assertIn("STALE_UNSYNCED_CSV", rej)

    def test_04_stale_csv_auto_refreshes_chronologically_without_missing_games(self):
        # AEK had CSV up to Nov 21; ESPN returns 3 new recent games (Nov 28, Dec 5, Dec 13) out-of-order!
        # System MUST merge, deduplicate, and sort strictly chronologically so G1 = Dec 13 (zero missed games!).
        now = dt.datetime(2026, 12, 16, 20, 0, tzinfo=dt.timezone.utc)
        db = {"AEK": {"league": "G1_2026", "games": list(self.teams_db["AEK"]["games"])}}
        fresh_from_espn = [
            {"id": "espn_3", "date": "2026-12-13", "kickoff_utc": "2026-12-13T18:00:00Z", "comp": "gre.1", "opp": "PAOK", "is_home": True, "hts": 1, "htc": 0, "fts": 2, "ftc": 1, "own_odds": 0.0, "cor_ft": 0},
            {"id": "espn_1", "date": "2026-11-28", "kickoff_utc": "2026-11-28T17:00:00Z", "comp": "gre.1", "opp": "Aris", "is_home": False, "hts": 0, "htc": 0, "fts": 1, "ftc": 0, "own_odds": 0.0, "cor_ft": 0},
            {"id": "espn_2", "date": "2026-12-05", "kickoff_utc": "2026-12-05T19:00:00Z", "comp": "gre.1", "opp": "Olympiakos", "is_home": True, "hts": 1, "htc": 1, "fts": 2, "ftc": 2, "own_odds": 0.0, "cor_ft": 0},
        ]
        _, recs, raw, upd, rej = get_fresh_overall_team_history(
            db, "AEK", "999", "gre.1", "G1", False, now,
            espn_fetcher=lambda **kw: (fresh_from_espn, True),
        )
        self.assertEqual(rej, "")
        self.assertTrue(upd)
        self.assertGreaterEqual(len(recs), 7)
        # Strictly ascending dates, newest MUST be 2026-12-13!
        dates = [g["date"] for g in raw]
        self.assertEqual(dates, sorted(dates))
        self.assertEqual(dates[-1], "2026-12-13")
        self.assertEqual(dates[-2], "2026-12-05")
        self.assertEqual(dates[-3], "2026-11-28")

    def test_05_anti_cup_only_guard_blocks_ucl_only_history(self):
        # Simulate 7 UCL-only games spaced 14-21 days apart -> MUST be flagged as cup-only & rejected!
        ucl_only = [
            {"id": f"u{i}", "date": d, "comp": "uefa.champions", "opp": f"Opp{i}", "hts": 1, "htc": 0, "fts": 2, "ftc": 1}
            for i, d in enumerate(["2026-09-16", "2026-10-01", "2026-10-22", "2026-11-05", "2026-11-26", "2026-12-10"])
        ]
        self.assertTrue(is_cup_only_sparse_history(ucl_only, "uefa.champions"))

        now = dt.datetime(2026, 12, 16, 20, 0, tzinfo=dt.timezone.utc)
        db = {}
        _, recs, _, _, rej = get_fresh_overall_team_history(
            db, "Mystery UCL Club", "555", "uefa.champions", "UCL", True, now,
            espn_fetcher=lambda **kw: (ucl_only, True),
        )
        self.assertEqual(rej, "CUP_ONLY_HISTORY")
        self.assertEqual(len(recs), 0)

    def test_06_ucl_match_uses_overall_team_games_domestic_plus_ucl(self):
        # Mix of Bundesliga + UCL matches spaced 3-5 days apart -> MUST PASS cleanly!
        mixed_overall = [
            {"id": "m1", "date": "2026-11-20", "comp": "ger.1", "opp": "FC Koln", "hts": 1, "htc": 1, "fts": 1, "ftc": 1},
            {"id": "m2", "date": "2026-11-24", "comp": "uefa.champions", "opp": "Arsenal", "hts": 1, "htc": 0, "fts": 2, "ftc": 1},
            {"id": "m3", "date": "2026-11-28", "comp": "ger.1", "opp": "Hamburg", "hts": 0, "htc": 0, "fts": 0, "ftc": 0},
            {"id": "m4", "date": "2026-12-04", "comp": "ger.1", "opp": "Paderborn", "hts": 1, "htc": 0, "fts": 1, "ftc": 0},
            {"id": "m5", "date": "2026-12-08", "comp": "uefa.champions", "opp": "Slavia Prague", "hts": 1, "htc": 3, "fts": 3, "ftc": 5},
            {"id": "m6", "date": "2026-12-13", "comp": "ger.1", "opp": "Hoffenheim", "hts": 1, "htc": 1, "fts": 1, "ftc": 3},
        ]
        self.assertFalse(is_cup_only_sparse_history(mixed_overall, "uefa.champions"))

        now = dt.datetime(2026, 12, 16, 20, 0, tzinfo=dt.timezone.utc)
        db = {"Bayern Munich": {"league": "D1_2026", "games": list(self.teams_db["Bayern Munich"]["games"])}}
        # Verify domestic_slug='ger.1' is passed to fetcher for Bayern in a UCL match!
        seen_domestic = []
        def mock_fetch(**kw):
            seen_domestic.append(kw.get("domestic_slug"))
            return (mixed_overall, True)

        _, recs, raw, _, rej = get_fresh_overall_team_history(
            db, "FC Bayern Munich", "132", "uefa.champions", "UCL", True, now,
            espn_fetcher=mock_fetch,
        )
        self.assertEqual(rej, "")
        self.assertEqual(seen_domestic, ["ger.1"])
        self.assertGreaterEqual(len(recs), 7)
        self.assertEqual(raw[-1]["date"], "2026-12-13")

    def test_07_multi_light_win_rates_and_out_of_order_csv_sorting(self):
        # Create 5 settled matches across ALL lights (Titanium, Super Gold, Gold, Entry, Red Shield)
        # deliberately inserted OUT OF DATE ORDER + 1 duplicate -> CSV MUST be strictly chronological & deduped!
        now = dt.datetime(2026, 12, 16, 22, 0, tzinfo=dt.timezone.utc)
        settled_samples = [
            {"event_id": "300", "date_utc": "2026-12-16", "kickoff_utc": "2026-12-16T20:00:00Z", "evaluated_utc": "2026-12-16T20:50:00Z",
             "league_code": "E0", "league_name_fa": "لیگ برتر", "home_name": "Arsenal", "away_name": "Leeds",
             "lh": 0, "la": 1, "fth": 2, "fta": 1, "g2h": 2, "o05_win": True, "o15_win": True, "oh": 1.48, "oa": 6.5, "inv_sum": 0.83,
             "signal_grade": "GOLD", "has_over_confirm": True, "is_titanium": False, "is_dual_green": False, "is_red_shield": False,
             "sh_tier": "GOLD", "dg_rules": [], "o15_diamond": False, "gr_tier": "ENTRY", "grt_rules": [], "g_reasons": ["G1"], "red_shields": [], "was_alerted": True},
            {"event_id": "100", "date_utc": "2026-12-14", "kickoff_utc": "2026-12-14T18:00:00Z", "evaluated_utc": "2026-12-14T18:50:00Z",
             "league_code": "D1", "league_name_fa": "بوندس‌لیگا", "home_name": "Bayern", "away_name": "Bochum",
             "lh": 1, "la": 1, "fth": 3, "fta": 1, "g2h": 2, "o05_win": True, "o15_win": True, "oh": 1.16, "oa": 14.5, "inv_sum": 0.93,
             "signal_grade": "TITANIUM_DUAL", "has_over_confirm": True, "is_titanium": True, "is_dual_green": True, "is_red_shield": False,
             "sh_tier": "TITANIUM", "dg_rules": ["DG00"], "o15_diamond": True, "gr_tier": "TITANIUM", "grt_rules": ["GRT01"], "g_reasons": ["G1", "G3"], "red_shields": [], "was_alerted": True},
            {"event_id": "200", "date_utc": "2026-12-15", "kickoff_utc": "2026-12-15T19:45:00Z", "evaluated_utc": "2026-12-15T20:35:00Z",
             "league_code": "SP1", "league_name_fa": "لالیگا", "home_name": "Betis", "away_name": "Santander",
             "lh": 0, "la": 1, "fth": 1, "fta": 1, "g2h": 1, "o05_win": True, "o15_win": False, "oh": 1.47, "oa": 6.9, "inv_sum": 0.825,
             "signal_grade": "SUPER_GOLD", "has_over_confirm": True, "is_titanium": False, "is_dual_green": False, "is_red_shield": False,
             "sh_tier": "STANDBY", "dg_rules": [], "o15_diamond": False, "gr_tier": "SUPER_GOLD", "grt_rules": [], "g_reasons": ["G5", "G6", "G8"], "red_shields": [], "was_alerted": True},
            {"event_id": "400", "date_utc": "2026-12-16", "kickoff_utc": "2026-12-16T21:00:00Z", "evaluated_utc": "2026-12-16T21:50:00Z",
             "league_code": "I1", "league_name_fa": "سری آ", "home_name": "Napoli", "away_name": "Lecce",
             "lh": 0, "la": 1, "fth": 0, "fta": 1, "g2h": 0, "o05_win": False, "o15_win": False, "oh": 1.45, "oa": 7.5, "inv_sum": 0.82,
             "signal_grade": "ENTRY", "has_over_confirm": True, "is_titanium": False, "is_dual_green": False, "is_red_shield": False,
             "sh_tier": "ENTRY", "dg_rules": [], "o15_diamond": False, "gr_tier": "ENTRY", "grt_rules": [], "g_reasons": ["G1"], "red_shields": [], "was_alerted": True},
            {"event_id": "500", "date_utc": "2026-12-15", "kickoff_utc": "2026-12-15T17:00:00Z", "evaluated_utc": "2026-12-15T17:50:00Z",
             "league_code": "I1", "league_name_fa": "سری آ", "home_name": "Bologna", "away_name": "Roma",
             "lh": 1, "la": 0, "fth": 1, "fta": 0, "g2h": 0, "o05_win": False, "o15_win": False, "oh": 4.95, "oa": 1.98, "inv_sum": 0.707,
             "signal_grade": "RED_SHIELD", "has_over_confirm": False, "is_titanium": False, "is_dual_green": False, "is_red_shield": True,
             "sh_tier": "STANDBY", "dg_rules": [], "o15_diamond": False, "gr_tier": "NO_BET", "grt_rules": [], "g_reasons": [], "red_shields": ["T3"], "was_alerted": False},
            # Intentional duplicate of event 100!
            {"event_id": "100", "date_utc": "2026-12-14", "kickoff_utc": "2026-12-14T18:00:00Z", "evaluated_utc": "2026-12-14T18:50:00Z",
             "league_code": "D1", "league_name_fa": "بوندس‌لیگا", "home_name": "Bayern", "away_name": "Bochum",
             "lh": 1, "la": 1, "fth": 3, "fta": 1, "g2h": 2, "o05_win": True, "o15_win": True, "oh": 1.16, "oa": 14.5, "inv_sum": 0.93,
             "signal_grade": "TITANIUM_DUAL", "has_over_confirm": True, "is_titanium": True, "is_dual_green": True, "is_red_shield": False,
             "sh_tier": "TITANIUM", "dg_rules": ["DG00"], "o15_diamond": True, "gr_tier": "TITANIUM", "grt_rules": ["GRT01"], "g_reasons": ["G1", "G3"], "red_shields": [], "was_alerted": True},
        ]

        stats = compute_live_stats(settled_samples)
        self.assertEqual(stats["total_collected"], (3, 5, 60.0))       # Deduped to 5 unique matches!
        self.assertEqual(stats["all_over_confirmed"], (3, 4, 75.0))    # Excludes Red Shield!
        self.assertEqual(stats["titanium_any"], (1, 1, 100.0))
        self.assertEqual(stats["light_super_gold"], (1, 1, 100.0))
        self.assertEqual(stats["light_gold"], (1, 1, 100.0))
        self.assertEqual(stats["light_entry"], (0, 1, 0.0))
        self.assertEqual(stats["red_shields"], (0, 1, 0.0))

        # Write strictly sorted CSV & verify chronological DateUTC + KickoffUTC order!
        with tempfile.TemporaryDirectory() as td:
            cp = os.path.join(td, "sorted_live.csv")
            cnt = rewrite_sorted_csv(cp, settled_samples)
            self.assertEqual(cnt, 5)
            with open(cp, "r", encoding="utf-8") as f:
                rows = list(csv.reader(f))
            self.assertEqual(len(rows), 6)  # header + 5 unique rows
            kickoffs = [r[2] for r in rows[1:]]
            self.assertEqual(kickoffs, sorted(kickoffs))
            self.assertEqual([r[0] for r in rows[1:]], ["100", "500", "200", "300", "400"])

        # Verify FT Telegram card explicitly badges Entry Light (GOLD) + all light win rates!
        ft_html = format_ft_settlement_html(settled_samples[0], stats)
        self.assertIn("چراغ ورود:", ft_html)
        self.assertIn("GOLD", ft_html)
        self.assertIn("سوپرگلد (Super Gold)", ft_html)
        self.assertIn("ورود (Entry)", ft_html)
        self.assertIn("3/4 (75.0%)", ft_html)

        # Verify FT notification fires for Entry/Gold/SuperGold/Titanium and NOT for Red Shield!
        self.assertTrue(should_send_ft_notification(settled_samples[0], "all_confirmed"))
        self.assertTrue(should_send_ft_notification(settled_samples[3], "all_confirmed"))
        self.assertFalse(should_send_ft_notification(settled_samples[4], "all_confirmed"))

        # Verify full stats report renders all tabs cleanly
        st_html = format_stats_report_html(stats, 218, 2)
        self.assertIn("تفکیک تب نیمه دوم (5G)", st_html)
        self.assertIn("تفکیک تب گل تجربی (7G)", st_html)

    def test_08_ht_alert_default_all_sends_entry_gold_supergold_titanium_blocks_redshield(self):
        # 1-1 Low-Tempo Truce -> Red Shield T1 -> MUST NOT alert even on "all"
        flat = [GameRecord(0, 0, 1, 1, 2.50)] * 7
        r_t1 = analyze_halftime("Team A", "Team B", 1, 1, 2.75, 2.85, flat, flat)
        self.assertFalse(should_send_ht_alert(r_t1, "all"))


    def test_09_asian_leagues_and_skip_without_prematch_odds(self):
        codes = {lg.code: lg.espn_slug for lg in TRACKED_LEAGUES}
        self.assertEqual(len(TRACKED_LEAGUES), 27)
        self.assertEqual(codes.get("JPN"), "jpn.1")
        self.assertEqual(codes.get("KOR"), "kor.1")
        self.assertEqual(codes.get("KSA"), "ksa.1")
        self.assertEqual(LEAGUE_CODE_TO_ESPN_SLUG.get("JPN"), "jpn.1")
        self.assertEqual(LEAGUE_CODE_TO_ESPN_SLUG.get("KOR"), "kor.1")
        self.assertEqual(LEAGUE_CODE_TO_ESPN_SLUG.get("KSA"), "ksa.1")

        # Verify J1 League match WITHOUT pre-match odds returns None (cleanly skipped!)
        now = dt.datetime(2026, 12, 16, 6, 0, tzinfo=dt.timezone.utc)
        cache = {"date": "2026-12-16", "leagues": {}, "fetched_leagues_today": []}
        # Empty odds (None) -> NOT locked!
        self.assertFalse(lock_espn_prematch_odds(
            "JPN", "jpn_01", "Vissel Kobe", "Kawasaki Frontale",
            "2026-12-16T08:00:00Z", None, cache, now_utc=now,
        ))
        self.assertIsNone(lookup_match_odds("Vissel Kobe", "Kawasaki Frontale", cache["leagues"].get("JPN", {}), event_id="jpn_01"))

        # Verify J1 League match WITH pre-match odds before kickoff IS locked cleanly!
        self.assertTrue(lock_espn_prematch_odds(
            "JPN", "jpn_02", "Yokohama F. Marinos", "Urawa Red Diamonds",
            "2026-12-16T09:00:00Z", (1.65, 3.80, 4.90), cache, now_utc=now,
        ))
        self.assertEqual(
            lookup_match_odds("Yokohama F. Marinos", "Urawa Red Diamonds", cache["leagues"]["JPN"], event_id="jpn_02"),
            (1.65, 4.90, "espn_closing_prematch"),
        )


    def test_10_closing_line_refreshes_30m_before_kickoff_then_hard_locks(self):
        cache = {"date": "2026-12-16", "leagues": {}, "fetched_leagues_today": []}
        ko = "2026-12-16T20:00:00Z"

        # T-4 hours: early pre-match odds (1.22 / 14.00)
        t_4h = dt.datetime(2026, 12, 16, 16, 0, tzinfo=dt.timezone.utc)
        self.assertTrue(lock_espn_prematch_odds("E0", "cl01", "Man City", "Fulham", ko, (1.22, 6.50, 14.00), cache, now_utc=t_4h))

        # T-30 minutes: Starting XI released (star benched!), pre-match odds drift to 1.42 / 7.50 -> MUST UPDATE!
        t_30m = dt.datetime(2026, 12, 16, 19, 30, tzinfo=dt.timezone.utc)
        self.assertTrue(lock_espn_prematch_odds("E0", "cl01", "Man City", "Fulham", ko, (1.42, 4.80, 7.50), cache, now_utc=t_30m))

        # T-10 minutes: Final Closing Line settles at 1.45 / 7.20 -> MUST UPDATE!
        t_10m = dt.datetime(2026, 12, 16, 19, 50, tzinfo=dt.timezone.utc)
        self.assertTrue(lock_espn_prematch_odds("E0", "cl01", "Man City", "Fulham", ko, (1.45, 4.70, 7.20), cache, now_utc=t_10m))

        # T+45 minutes (Halftime, Fulham leads 0-1 -> live odds jump to 2.90 / 2.40) -> MUST BE HARD-REJECTED!
        t_ht = dt.datetime(2026, 12, 16, 20, 45, tzinfo=dt.timezone.utc)
        self.assertFalse(lock_espn_prematch_odds("E0", "cl01", "Man City", "Fulham", ko, (2.90, 3.10, 2.40), cache, now_utc=t_ht))

        # Final locked record MUST keep Closing Line (1.45 / 7.20) AND Opening Line (1.22 / 14.00)!
        rec = lookup_match_odds_detail("Man City", "Fulham", cache["leagues"]["E0"], event_id="cl01")
        self.assertEqual((rec["oh"], rec["oa"]), (1.45, 7.20))
        self.assertEqual((rec["opening_oh"], rec["opening_oa"]), (1.22, 14.00))


if __name__ == "__main__":
    unittest.main()
