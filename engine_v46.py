"""
HEAD COACH v46.2 Pro — Exact Python Halftime Quantitative Engine
100% parity with Flutter core_engine.dart (v46.2 Pro):
  - 2nd Half Tab: DG00..DG15 (376/376), O15_01 Diamond (26/26), ovSG / ovGold / ovEntry + Live SOT Unlock
  - Goal Reason 7G Tab: GRT01..GRT09 Hardened (271/271), G1..G8 Reasons, T1..T5 Red Shields
  - Built-in +EV Fair Odds Price Gate & Time-Decay Minute 55-60 Guidance
"""

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class GameRecord:
    hts: int
    htc: int
    fts: int
    ftc: int
    own_odds: float = 0.0
    cor_ft: int = 0

    @property
    def htt(self) -> int:
        return self.hts + self.htc

    @property
    def ftt(self) -> int:
        return self.fts + self.ftc

    @property
    def h2s(self) -> int:
        return max(0, self.fts - self.hts)

    @property
    def h2c(self) -> int:
        return max(0, self.ftc - self.htc)

    @property
    def h2t(self) -> int:
        return self.h2s + self.h2c

    @classmethod
    def from_dict(cls, d: Dict) -> "GameRecord":
        hts = int(d.get("hts", 0))
        htc = int(d.get("htc", 0))
        fts = max(hts, int(d.get("fts", hts)))
        ftc = max(htc, int(d.get("ftc", htc)))
        return cls(
            hts=hts,
            htc=htc,
            fts=fts,
            ftc=ftc,
            own_odds=float(d.get("own_odds", 0.0) or 0.0),
            cor_ft=int(d.get("cor_ft", 0) or 0),
        )


@dataclass
class AnalysisOutput:
    home_name: str
    away_name: str
    lh: int
    la: int
    oh: float
    oa: float
    inv_sum: float
    min_odds: float
    window_games: int
    # 2nd Half Tab
    sh_tier: str                       # TITANIUM | SUPER_GOLD | GOLD | ENTRY | NO_BET | STANDBY
    dg_rules: List[str] = field(default_factory=list)
    o15_diamond: bool = False
    titanium_ring: bool = False
    live_sot_unlock: bool = False
    # Goal Reason 7G Tab
    gr_tier: str = "STANDBY"           # TITANIUM | SUPER_GOLD | GOLD | ENTRY | NO_BET | STANDBY
    grt_rules: List[str] = field(default_factory=list)
    g_reasons: List[str] = field(default_factory=list)
    red_shields: List[str] = field(default_factory=list)
    # 7G Team Identity
    home_power_tier: int = 0
    away_power_tier: int = 0
    c7_o25: int = 0
    c7_o35: int = 0
    c7_z00: int = 0
    fav_avg_scored: float = 0.0
    fav_composure_pct: float = 0.0
    # Final Action & Price Gate (+EV)
    signal_grade: str = "STANDBY"      # TITANIUM_DUAL | TITANIUM | DUAL_GREEN | SUPER_GOLD | GOLD | ENTRY | RED_SHIELD | STANDBY
    is_titanium: bool = False
    is_dual_green: bool = False
    is_red_shield: bool = False
    realistic_prob_pct: float = 78.5
    fair_odds_o05: float = 1.27
    min_ev_odds_o05: float = 1.32
    recommended_stake_pct: str = "0%"
    headline_fa: str = ""
    advice_fa: str = ""
    # Live 1H stats (optional telemetry)
    shots_h: int = 0
    shots_a: int = 0
    sot_h: int = 0
    sot_a: int = 0
    corners_h: int = 0
    corners_a: int = 0
    red_h: int = 0
    red_a: int = 0


def _power_tier(avg_odds: float) -> int:
    if avg_odds <= 1.60:
        return 1  # Giant ~1.4
    if avg_odds <= 2.10:
        return 2  # Strong ~1.85
    if avg_odds <= 3.10:
        return 3  # Mid ~2.5
    return 4      # Weak 3.5+


def _ht_state(s: int, c: int) -> str:
    if s == 0 and c == 0:
        return "0-0"
    if s == c:
        return "DRAW_G"
    return "LEAD" if s > c else "TRAIL"


def _analyze_goal_dna(g5: List[GameRecord]) -> Dict:
    # g5[0] is G1 (most recent), g5[4] is G5 (oldest)
    fts_arr = sorted(g.fts for g in g5)
    raw_cap_score_ft = fts_arr[3]
    h2s_arr = sorted(g.h2s for g in g5)
    cap_score_2h = h2s_arr[3]
    g1, g2 = g5[0], g5[1]

    def streak(pred) -> int:
        c = 0
        for g in g5:
            if pred(g):
                c += 1
            else:
                break
        return c

    no_score_streak = streak(lambda g: g.fts == 0)
    clean_sheet_streak = streak(lambda g: g.ftc == 0)
    no_score_2h_streak = streak(lambda g: g.h2s == 0)
    clean_sheet_2h_streak = streak(lambda g: g.h2c == 0)
    conceded_2h_last2 = (g1.h2c >= 1 and g2.h2c >= 1)
    active_2h_count = sum(1 for g in g5 if g.h2t >= 1)
    scored_2h_count = sum(1 for g in g5 if g.h2s >= 1)
    conceded_ft_count = sum(1 for g in g5 if g.ftc >= 1)

    raw_blown = (g1.hts > g1.htc) and not (g1.fts > g1.ftc) and g1.h2c > 0
    blown_ht_lead_lesson = raw_blown and not (raw_cap_score_ft >= 3 and cap_score_2h >= 2)
    insurance_goal_drive = raw_blown and (raw_cap_score_ft >= 3 and cap_score_2h >= 2)
    always_2h_active = (active_2h_count >= 4 and scored_2h_count >= 4)
    unfinished_giant = (raw_cap_score_ft >= 2) and (
        (g1.fts >= 2 and g2.fts >= 2) or insurance_goal_drive
    )
    conceded_2h_habit = (
        sum(1 for g in g5 if g.h2c >= 1) >= 3 or conceded_ft_count >= 4
    ) and clean_sheet_streak <= 1
    g2_exp_g1_silent = (g2.h2t >= 2 and g1.h2t == 0)

    return {
        "capScoreFT": raw_cap_score_ft,
        "capScore2H": cap_score_2h,
        "noScoreStreak": no_score_streak,
        "cleanSheetStreak": clean_sheet_streak,
        "noScore2HStreak": no_score_2h_streak,
        "cleanSheet2HStreak": clean_sheet_2h_streak,
        "conceded2HLast2": conceded_2h_last2,
        "active2HCount": active_2h_count,
        "scored2HCount": scored_2h_count,
        "blownHTLeadLesson": blown_ht_lead_lesson,
        "always2HActive": always_2h_active,
        "unfinishedGiant": unfinished_giant,
        "conceded2HHabit": conceded_2h_habit,
        "g2ExpG1Silent": g2_exp_g1_silent,
    }


def analyze_halftime(
    home_name: str,
    away_name: str,
    lh: int,
    la: int,
    oh: float,
    oa: float,
    home_history_chron: List[GameRecord],
    away_history_chron: List[GameRecord],
    shots_h: int = 0,
    shots_a: int = 0,
    sot_h: int = 0,
    sot_a: int = 0,
    corners_h: int = 0,
    corners_a: int = 0,
    red_h: int = 0,
    red_a: int = 0,
    home_power_tier: int = 0,
    away_power_tier: int = 0,
) -> Optional[AnalysisOutput]:
    """
    Runs exact HEAD COACH v46.2 Pro evaluation.
    home_history_chron & away_history_chron are chronological (oldest -> newest).
    Requires at least 5 recent games for both sides (7+ unlocks GRT01..09 Titanium).
    """
    if len(home_history_chron) < 5 or len(away_history_chron) < 5:
        return None

    has_full_7g = len(home_history_chron) >= 7 and len(away_history_chron) >= 7
    # Reverse so index 0 is G1 (most recent), matching Flutter core_engine.dart
    h5 = list(reversed(home_history_chron[-5:]))
    a5 = list(reversed(away_history_chron[-5:]))
    h7 = list(reversed(home_history_chron[-7:])) if has_full_7g else h5
    a7 = list(reversed(away_history_chron[-7:])) if has_full_7g else a5

    H = _analyze_goal_dna(h5)
    A = _analyze_goal_dna(a5)

    g1h = lh + la
    ht_diff = lh - la
    abs_diff_1h = abs(ht_diff)
    oh = max(1.01, min(30.0, float(oh)))
    oa = max(1.01, min(30.0, float(oa)))
    min_o = min(oh, oa)
    max_o = max(oh, oa)
    odds_ratio = max_o / max(1.01, min_o)
    inv_sum = (1.0 / oh) + (1.0 / oa)
    p_prod = (1.0 / oh) * (1.0 / oa)
    is_bal = abs(oh - oa) <= 0.45
    fav_h = oh < oa
    fav_lead = (lh - la) if fav_h else (la - lh)
    fav_not_lead = (oh < oa and lh <= la) or (oa < oh and la <= lh)
    fav_trail = (oh < oa and lh < la) or (oa < oh and la < lh)

    # Live 1H Pressure Telemetry
    tot_sot = sot_h + sot_a
    tot_shots = shots_h + shots_a
    sot_entered = (tot_sot > 0 or tot_shots > 0)
    pr_high_sot = sot_entered and tot_sot >= 5
    dog_red_1h = 0 if is_bal else (red_a if fav_h else red_h)
    has_dog_red_boost = (not is_bal) and fav_lead <= 0 and dog_red_1h >= 1
    is_fav_blowout_3 = (not is_bal) and fav_lead >= 3

    # 5G Aggregates
    comb_avg_2h = (sum(g.h2t for g in h5) + sum(g.h2t for g in a5)) / 5.0
    comb_avg_ft = (sum(g.ftt for g in h5) + sum(g.ftt for g in a5)) / 5.0
    comb_avg_1h = (sum(g.htt for g in h5) + sum(g.htt for g in a5)) / 5.0
    comb_o25 = sum(1 for g in h5 + a5 if g.ftt >= 3)
    comb_o35 = sum(1 for g in h5 + a5 if g.ftt >= 4)
    comb_u15 = sum(1 for g in h5 + a5 if g.ftt <= 1)
    comb_00_2h = sum(1 for g in h5 + a5 if g.h2t == 0)

    # 1H MLE for fhTrap
    logit_1h = -4.8338 + 6.7439 * inv_sum + 0.3936 * math.log(min_o) + 0.9062 * p_prod
    p_1h = 1.0 / (1.0 + math.exp(-logit_1h))
    fh_sg = p_1h >= 0.7866
    fh_gold = (not fh_sg) and p_1h >= 0.7636
    fh_entry = (not fh_sg) and (not fh_gold) and p_1h >= 0.7580
    fh_trap = (not fh_sg) and (not fh_gold) and (not fh_entry) and (
        inv_sum <= 0.72
        or (inv_sum <= 0.74 and comb_avg_1h <= 1.8 and comb_avg_ft <= 4.2)
        or (inv_sum <= 0.73 and comb_u15 >= 4)
    )
    fh_trap_00 = fh_trap and g1h == 0

    fav_games = h5 if fav_h else a5
    dog_games = a5 if fav_h else h5
    fav_lh = lh if fav_h else la
    dog_lh = la if fav_h else lh
    fav_dna = H if fav_h else A
    dog_dna = A if fav_h else H

    fav_hcp_m05 = (not is_bal) and min_o <= 1.25 and fav_lead <= 0
    fav_hcp_p05_g = (not is_bal) and (
        (min_o <= 1.40 and fav_lead <= 0) or (odds_ratio >= 4.5 and fav_lead <= 0)
    )
    fav_hcp_p15_sg = (not is_bal) and (
        (min_o <= 1.40 and fav_lead <= 0) or odds_ratio >= 5.0
    )
    fav_cap_filled = fav_lh >= fav_dna["capScoreFT"] and fav_dna["capScoreFT"] > 0
    g1d_trap = fav_games[0].h2s == 0 and dog_games[0].h2c >= 2

    # =========================================================================
    # 1. 2ND HALF TAB TITANIUM (DG00..DG15 — 376/376) + O15_01 DIAMOND (26/26)
    # =========================================================================
    t2_core_old = (
        (inv_sum >= 0.90 and fav_lead <= 0 and comb_o25 >= 8)
        or (min_o <= 1.25 and fav_lead <= 0 and comb_o25 >= 8)
        or (inv_sum >= 0.90 and dog_lh >= 1 and comb_o25 >= 8)
    )
    dg00 = t2_core_old or (
        ((not is_bal) and fav_lead < 0 and min_o <= 1.35 and comb_o25 >= 8)
        or ((not is_bal) and fav_lead < 0 and min_o <= 1.25 and comb_00_2h == 0)
        or (fav_hcp_m05 and comb_00_2h == 0 and dog_games[0].fts >= 2)
        or (
            fav_hcp_m05
            and comb_00_2h <= 1
            and (fav_dna["blownHTLeadLesson"] or fav_dna["unfinishedGiant"])
            and dog_games[0].fts >= 2
        )
    )

    comb_btts = sum(1 for g in h5 + a5 if g.fts >= 1 and g.ftc >= 1)
    comb_sc2h = H["scored2HCount"] + A["scored2HCount"]
    comb_h2_2p = sum(1 for g in h5 + a5 if g.h2t >= 2)
    fav_sc2h_cnt = fav_dna["scored2HCount"]
    fav_cap_s2h = fav_dna["capScore2H"]
    fav_sum_h2t = sum(g.h2t for g in fav_games)
    dog_scored_ft = sum(1 for g in dog_games if g.fts >= 1)
    dog_sum_ftc = sum(g.ftc for g in dog_games)
    dog_conc_2h = sum(1 for g in dog_games if g.h2c >= 1)

    dg_map = {
        "DG00": dg00,
        "DG01": g1h >= 2 and inv_sum >= 0.89 and comb_avg_ft >= 7.2 and fav_cap_s2h >= 2,
        "DG02": (not is_bal) and fav_lead <= 0 and min_o <= 1.25 and comb_sc2h >= 7 and dog_scored_ft >= 4,
        "DG03": (not is_bal) and dog_lh >= 1 and min_o <= 1.65 and comb_o35 >= 6 and fav_sc2h_cnt == 5,
        "DG04": (not is_bal) and fav_lead < 0 and odds_ratio >= 4.5 and comb_btts >= 7 and fav_sum_h2t >= 10,
        "DG05": lh == la and g1h >= 2 and min_o <= 1.65 and inv_sum < 0.89 and fav_sc2h_cnt <= 4 and comb_avg_ft >= 6.6 and dog_dna["conceded2HLast2"],
        "DG06": abs_diff_1h == 1 and min_o <= 1.42 and comb_avg_ft >= 7.2 and dog_dna["always2HActive"],
        "DG07": lh >= 1 and la >= 1 and odds_ratio >= 4.5 and comb_o35 >= 5 and dog_sum_ftc >= 11,
        "DG08": (not is_bal) and fav_lead >= 2 and min_o <= 1.20 and comb_o25 >= 7 and fav_sum_h2t >= 10,
        "DG09": (not is_bal) and fav_lead >= 2 and min_o <= 1.20 and comb_u15 <= 1 and dog_dna["conceded2HLast2"],
        "DG10": g1h == 0 and min_o <= 1.25 and comb_btts >= 7,
        "DG11": (not is_bal) and fav_lead >= 2 and odds_ratio >= 4.5 and comb_o35 >= 6 and fav_dna["conceded2HHabit"],
        "DG12": (not is_bal) and dog_lh >= 1 and min_o <= 1.42 and comb_o25 >= 8 and dog_games[0].ftc >= 2,
        "DG13": lh >= 1 and la >= 1 and odds_ratio >= 4.5 and comb_h2_2p >= 7 and dog_dna["conceded2HLast2"],
        "DG14": g1h >= 2 and min_o <= 1.20 and comb_o25 >= 7 and dog_conc_2h >= 4,
        "DG15": lh >= 1 and la >= 1 and min_o <= 1.50 and comb_h2_2p >= 7 and fav_sc2h_cnt == 5,
    }
    dg_rules = [k for k, v in dg_map.items() if v]
    t2_core = len(dg_rules) > 0
    o15_diamond = (
        (not is_bal) and dog_lh >= 1 and inv_sum >= 0.90 and comb_o35 >= 6 and fav_games[0].fts >= 2
    )
    t2_zone = t2_core or (
        not g1d_trap
        and (
            (inv_sum >= 0.87 and fav_lead <= 0 and comb_o25 >= 7)
            or (min_o <= 1.32 and fav_lead <= 0 and comb_o25 >= 7)
            or (inv_sum >= 0.87 and dog_lh >= 1 and comb_o25 >= 7)
            or (fav_hcp_m05 and comb_00_2h <= 1)
            or (fav_hcp_p05_g and comb_o25 >= 7 and comb_00_2h <= 1)
            or ((not is_bal) and min_o <= 1.35 and fav_lead < 0 and comb_o25 >= 7)
            or (lh == la and lh >= 1 and inv_sum >= 0.88 and comb_00_2h <= 1)
        )
    )
    t2_near = (not t2_core) and t2_zone

    # =========================================================================
    # 2. 2ND HALF OVER 0.5 TIERS (ovSG / ovGold / ovEntry + Live SOT Unlock)
    # =========================================================================
    tot_fts_10 = sum(g.fts for g in h5 + a5)
    mod_fav_mismatch = (
        (not is_bal) and (not g1d_trap) and 1.45 < min_o <= 1.80
        and fav_not_lead and fav_dna["scored2HCount"] >= 4
        and sum(1 for g in dog_games if g.h2c >= 1) >= 4
    )
    mod_fav_active = (
        (not is_bal) and (not g1d_trap) and 1.45 < min_o <= 1.75
        and fav_not_lead and comb_00_2h <= 1 and not fav_cap_filled
    )
    mod_fav_trail = (
        (not is_bal) and (not g1d_trap) and 1.45 < min_o <= 1.75
        and fav_trail and comb_00_2h <= 1
    )
    bal_shootout = is_bal and comb_00_2h <= 1 and (
        (H["active2HCount"] >= 4 and A["active2HCount"] >= 4 and inv_sum >= 0.81)
        or (tot_fts_10 >= 15 and inv_sum >= 0.80)
    )

    ov_sg_veto = (comb_00_2h >= 3 and comb_o25 <= 4) or dog_dna["cleanSheet2HStreak"] >= 3
    ov_gold_veto = g1h == 0 and fav_dna["noScore2HStreak"] >= 2
    ov_entry_veto = g1h == 0 and (
        comb_00_2h >= 3
        or fav_dna["noScoreStreak"] >= 1
        or (fav_games[0].htt == 0 and dog_games[0].htt == 0)
    )

    ov_sg_raw = (not g1d_trap) and (
        (min_o <= 1.35 and fav_trail)
        or (min_o <= 1.30 and fav_not_lead)
        or (inv_sum >= 0.90 and fav_not_lead)
        or fav_hcp_m05
        or (fav_hcp_p05_g and comb_o25 >= 7 and comb_00_2h <= 1)
        or (fav_hcp_p05_g and (fav_dna["blownHTLeadLesson"] or fav_dna["g2ExpG1Silent"]) and comb_00_2h <= 2)
        or (has_dog_red_boost and (fav_hcp_p05_g or fav_hcp_p15_sg))
    )
    ov_sg = ov_sg_raw and not ov_sg_veto

    ov_gold_raw = (not ov_sg) and (not g1d_trap) and (
        (ov_sg_raw and ov_sg_veto)
        or (min_o <= 1.45 and fav_not_lead and not fav_cap_filled)
        or (odds_ratio >= 6.0 and fav_not_lead)
        or (inv_sum >= 0.90 and comb_avg_2h >= 3.2)
        or (min_o <= 1.35 and comb_o25 >= 7)
        or (fav_hcp_p05_g and not fav_cap_filled)
        or (fav_hcp_p15_sg and fav_not_lead and not fav_cap_filled and comb_00_2h <= 2)
        or mod_fav_mismatch
    )
    ov_gold = ov_gold_raw and not ov_gold_veto

    ov_entry = (not ov_sg) and (not ov_gold) and (not g1d_trap) and (not ov_entry_veto) and (
        (ov_gold_raw and ov_gold_veto)
        or (min_o <= 1.55 and fav_trail)
        or (odds_ratio >= 4.0 and fav_not_lead and not fav_cap_filled)
        or (min_o <= 1.40 and comb_avg_ft >= 5.2 and not fav_cap_filled)
        or (inv_sum >= 0.87 and comb_avg_2h >= 2.8)
        or (fav_hcp_p15_sg and fav_lead == 1 and inv_sum >= 0.88)
        or mod_fav_active
        or mod_fav_trail
        or bal_shootout
    )
    is_ov_trap = fh_trap_00 or (g1d_trap and fav_not_lead and min_o <= 1.55)
    # Anti-explosion Under 3.5 check for pr_live_unlock parity
    sum_cap_2hs = H["capScore2H"] + A["capScore2H"]
    u3_strict = (inv_sum <= 0.72) or (sum_cap_2hs <= 2 and inv_sum < 0.80 and comb_00_2h >= 1 and not fav_trail)
    pr_live_unlock = (not (ov_sg or ov_gold or ov_entry)) and (not is_ov_trap) and pr_high_sot and (not is_fav_blowout_3) and (not u3_strict)

    if t2_core:
        sh_tier = "TITANIUM"
    elif ov_sg:
        sh_tier = "SUPER_GOLD"
    elif ov_gold:
        sh_tier = "GOLD"
    elif ov_entry or pr_live_unlock:
        sh_tier = "ENTRY"
    elif is_ov_trap:
        sh_tier = "NO_BET"
    else:
        sh_tier = "STANDBY"

    # =========================================================================
    # 3. GOAL REASON 7G ENGINE (GRT01..GRT09 HARDENED + G1..G8 + T1..T5)
    # =========================================================================
    f7 = h7 if fav_h else a7
    d7 = a7 if fav_h else h7
    w7 = len(h7)
    scale7 = 7.0 / w7

    c7_o25_raw = sum(1 for g in h7 + a7 if g.ftt >= 3)
    c7_o35_raw = sum(1 for g in h7 + a7 if g.ftt >= 4)
    c7_z00_raw = sum(1 for g in h7 + a7 if g.h2t == 0)
    c7_o25 = round(c7_o25_raw * scale7)
    c7_z00 = round(c7_z00_raw * scale7)

    f7_avg_scored = sum(g.fts for g in f7) / w7
    c7_avg_scored = (sum(g.fts for g in h7) + sum(g.fts for g in a7)) / w7
    f7_h2_goals_raw = sum(g.h2s for g in f7)
    f7_sc2h_raw = sum(1 for g in f7 if g.h2s >= 1)
    d7_co2h_raw = sum(1 for g in d7 if g.h2c >= 1)
    h7_co2h = round(sum(1 for g in h7 if g.h2c >= 1) * scale7)
    a7_co2h = round(sum(1 for g in a7 if g.h2c >= 1) * scale7)

    def composure(gs: List[GameRecord]) -> float:
        conc = [g for g in gs if g.ftc >= 1]
        if not conc:
            return 1.0
        return sum(1 for g in conc if g.fts >= 1) / len(conc)

    f7_fight = composure(f7)

    cur_h_st = _ht_state(lh, la)
    cur_a_st = _ht_state(la, lh)
    h_same = [g for g in h7 if _ht_state(g.hts, g.htc) == cur_h_st]
    a_same = [g for g in a7 if _ht_state(g.hts, g.htc) == cur_a_st]
    c7_sit_n = len(h_same) + len(a_same)
    c7_sit_hits = sum(1 for g in h_same + a_same if g.h2t >= 1)
    c7_sit_o05 = (c7_sit_hits / c7_sit_n) if c7_sit_n > 0 else 0.0

    def auto_tier(gs: List[GameRecord]) -> int:
        vo = [g.own_odds for g in gs if g.own_odds > 1.0]
        if not vo:
            return 3
        return _power_tier(sum(vo) / len(vo))

    h_tier = home_power_tier if home_power_tier in (1, 2, 3, 4) else auto_tier(h7)
    a_tier = away_power_tier if away_power_tier in (1, 2, 3, 4) else auto_tier(a7)
    f_tier = h_tier if fav_h else a_tier
    d_tier = a_tier if fav_h else h_tier

    tier_fav_giant = f_tier == 1
    tier_fav_top2 = f_tier in (1, 2)
    tier_gap_3 = (f_tier == 1 and d_tier == 4)

    grt_map = {
        "GRT01": has_full_7g and (not is_bal) and fav_lead <= 0 and tier_fav_top2 and c7_z00_raw == 0 and f7_h2_goals_raw >= 10,
        "GRT02": has_full_7g and g1h >= 2 and min_o <= 1.45 and f7_h2_goals_raw >= 10 and d7_co2h_raw >= 6,
        "GRT03": has_full_7g and abs_diff_1h == 1 and min_o <= 1.30 and c7_o35_raw >= 7 and f7_sc2h_raw >= 6,
        "GRT04": has_full_7g and abs_diff_1h == 1 and inv_sum >= 0.88 and c7_o35_raw >= 8 and f7_avg_scored >= 2.0 and f7[0].fts >= 1,
        "GRT05": has_full_7g and (not is_bal) and fav_lead >= 2 and inv_sum >= 0.90 and f7_avg_scored >= 2.25 and d7_co2h_raw >= 5,
        "GRT06": has_full_7g and g1h == 0 and min_o <= 1.30 and c7_o25_raw >= 10,
        "GRT07": has_full_7g and g1h >= 2 and tier_gap_3 and c7_o25_raw >= 11 and f7_avg_scored >= 2.25,
        "GRT08": has_full_7g and (not is_bal) and fav_lead <= 0 and inv_sum >= 0.90 and c7_o35_raw >= 8,
        "GRT09": has_full_7g and (not is_bal) and fav_lead < 0 and tier_fav_top2 and c7_o35_raw >= 8 and c7_avg_scored >= 3.4,
    }
    grt_rules = [k for k, v in grt_map.items() if v]
    grt_any = len(grt_rules) > 0

    leader_is_home = lh > la
    leader_co2h = 0 if lh == la else (h7_co2h if leader_is_home else a7_co2h)
    trailer_sc2h = 0 if lh == la else round(
        sum(1 for g in (a7 if leader_is_home else h7) if g.h2s >= 1) * scale7
    )

    g_map = {
        "G1": (not is_bal) and fav_lead <= 0 and (min_o <= 1.38 or (inv_sum >= 0.87 and c7_o25 >= 8)),
        "G2": g1h == 0 and c7_z00 <= 2 and (min_o <= 1.40 or inv_sum >= 0.86),
        "G3": lh == la and lh >= 1 and (inv_sum >= 0.84 or min_o <= 1.50),
        "G4": (not is_bal) and dog_lh >= 1 and inv_sum >= 0.85 and c7_o25 >= 8,
        "G5": (c7_z00 <= 1 and inv_sum >= 0.81) or (h7_co2h >= 5 and a7_co2h >= 5 and inv_sum >= 0.81),
        "G6": abs_diff_1h == 1 and inv_sum >= 0.81 and leader_co2h >= 5 and trailer_sc2h >= 4,
        "G7": tier_fav_giant and f7_avg_scored >= 2.0 and fav_lead <= 0 and f7_fight >= 0.70,
        "G8": c7_avg_scored >= 3.4 and f7_fight >= 0.75 and c7_sit_n >= 3 and c7_sit_o05 >= 0.85 and inv_sum >= 0.80,
    }
    g_reasons = [k for k, v in g_map.items() if v]

    t_map = {
        "T1": lh == 1 and la == 1 and inv_sum <= 0.745,
        "T2": g1h == 0 and inv_sum <= 0.74 and c7_z00 >= 3,
        "T3": g1h == 1 and inv_sum <= 0.73,
        "T4": (not is_bal) and fav_lead >= 2 and inv_sum <= 0.75,
        "T5": h_tier == 1 and a_tier == 1 and lh == la,
    }
    red_shields = [k for k, v in t_map.items() if v]

    any_titanium = t2_core or grt_any
    gr_trap_active = (len(red_shields) > 0) and (not any_titanium)

    if any_titanium:
        gr_tier = "TITANIUM"
    elif gr_trap_active:
        gr_tier = "NO_BET"
    elif len(g_reasons) >= 3:
        gr_tier = "SUPER_GOLD"
    elif len(g_reasons) == 2:
        gr_tier = "GOLD"
    elif len(g_reasons) == 1:
        gr_tier = "ENTRY"
    else:
        gr_tier = "STANDBY"

    # =========================================================================
    # 4. FINAL GRADE + CAAN BERRY +EV PRICE GATE
    # =========================================================================
    is_dual_green = (
        (not gr_trap_active)
        and (sh_tier in ("TITANIUM", "SUPER_GOLD", "GOLD", "ENTRY"))
        and (gr_tier in ("TITANIUM", "SUPER_GOLD", "GOLD"))
    )

    if t2_core and grt_any:
        grade = "TITANIUM_DUAL"
        prob = 94.0
        stake_str = "7.5% – 10% (فقط اگر ضریب >= 1.18؛ در غیر این‌صورت صبر تا دقیقه ۵۵-۶۰)"
        headline = "💎 قفل تیتانیوم دوبل (هم تب نیمه دوم و هم گل تجربی 7G)"
    elif any_titanium:
        grade = "TITANIUM"
        prob = 92.5
        stake_str = "5% – 7.5% (اگر ضریب >= 1.18 بود تا 10%)"
        headline = "💎 چراغ سبز تیتانیوم (Over 0.5 نیمه دوم)"
    elif gr_trap_active:
        grade = "RED_SHIELD"
        prob = 71.0
        stake_str = "0% — ورود ممنوع"
        headline = "⛔ سپر قرمز فعال — خطر بی‌گلی نیمه دوم"
    elif is_dual_green:
        grade = "DUAL_GREEN"
        prob = 89.0
        stake_str = "4% – 5% سرمایه"
        headline = "🟢 چراغ سبز دوموتوره (تأیید هم‌زمان تب نیمه دوم + 7G)"
    elif sh_tier == "SUPER_GOLD" or gr_tier == "SUPER_GOLD":
        grade = "SUPER_GOLD"
        prob = 88.5
        stake_str = "4% – 5% سرمایه"
        headline = "🌟 سیگنال سوپرگلد (Over 0.5 نیمه دوم)"
    elif sh_tier == "GOLD" or gr_tier == "GOLD":
        grade = "GOLD"
        prob = 84.8
        stake_str = "3% – 4% (با چک آمار زنده)"
        headline = "🟡 سیگنال گلد (تک‌موتوره — با احتیاط)"
    elif sh_tier == "ENTRY" or gr_tier == "ENTRY":
        grade = "ENTRY"
        prob = 83.5
        stake_str = "2% – 3% یا رد کردن"
        headline = "⚪ ورود سبک (تک‌دلیل)"
    else:
        grade = "STANDBY"
        prob = 78.0
        stake_str = "0%"
        headline = "⏸ خنثی — بدون لبه آماری"

    fair_odds = round(100.0 / prob, 2)
    # Require at least +3.5% EV margin before entering
    min_ev_odds = round((1.035 * 100.0) / prob, 2)

    if any_titanium:
        advice = (
            f"کف ضریب سودده (+EV): بالای {min_ev_odds:.2f} (ضریب منصفانه {fair_odds:.2f}). "
            f"اگر الان بین دو نیمه ضریب زیر {min_ev_odds:.2f} است، عجله نکن و تا دقیقه ۵۵–۶۰ صبر کن تا ضریب باز شود."
        )
    elif gr_trap_active:
        advice = f"سپر قرمز ({', '.join(red_shields)}) روشن شده است — روی گل این بازی اصلاً وارد نشو."
    elif grade in ("DUAL_GREEN", "SUPER_GOLD"):
        advice = (
            f"هم‌ترازی قوی بدون سپر قرمز. فقط اگر ضریب زنده بالای {min_ev_odds:.2f} بود وارد شو "
            f"(در ضریب‌های کوتاه‌تر تا دقیقه ۵۵–۶۰ صبر کن)."
        )
    else:
        advice = "سیگنال اولویت اول نیست؛ بدون تأیید قوی از ریتم بازی وارد نشو."

    return AnalysisOutput(
        home_name=home_name,
        away_name=away_name,
        lh=lh,
        la=la,
        oh=oh,
        oa=oa,
        inv_sum=round(inv_sum, 3),
        min_odds=round(min_o, 2),
        window_games=w7,
        sh_tier=sh_tier,
        dg_rules=dg_rules,
        o15_diamond=o15_diamond,
        titanium_ring=t2_near,
        live_sot_unlock=pr_live_unlock,
        gr_tier=gr_tier,
        grt_rules=grt_rules,
        g_reasons=g_reasons,
        red_shields=red_shields,
        home_power_tier=h_tier,
        away_power_tier=a_tier,
        c7_o25=c7_o25_raw,
        c7_o35=c7_o35_raw,
        c7_z00=c7_z00_raw,
        fav_avg_scored=round(f7_avg_scored, 2),
        fav_composure_pct=round(f7_fight * 100.0, 1),
        signal_grade=grade,
        is_titanium=any_titanium,
        is_dual_green=is_dual_green,
        is_red_shield=gr_trap_active,
        realistic_prob_pct=prob,
        fair_odds_o05=fair_odds,
        min_ev_odds_o05=min_ev_odds,
        recommended_stake_pct=stake_str,
        headline_fa=headline,
        advice_fa=advice,
        shots_h=shots_h,
        shots_a=shots_a,
        sot_h=sot_h,
        sot_a=sot_a,
        corners_h=corners_h,
        corners_a=corners_a,
        red_h=red_h,
        red_a=red_a,
    )
