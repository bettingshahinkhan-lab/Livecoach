"""
Free Public ESPN Soccer Multi-Task Client (v4.4 — Overall All-Comp 7G + Strict Date Dedup + Anti-Cup-Only Guard)
Tasks handled 100% free with ZERO API keys:
  1. Live Scoreboard Scan (HT / 46'-52' + Full Time FT)
  2. Free Pre-Match 1X2 Odds Extraction (locked strictly before kickoff!)
  3. Live 1H Stats (Shots, SOT, Corners, Red Cards)
  4. Overall All-Competition 7G Team Schedule Fetcher:
     - ALWAYS queries `soccer/all/teams/{id}/schedule` (domestic league + domestic cups + UCL/UEL!)
     - If `domestic_slug` is known (especially for UCL/UEL/UECL matches!), ALSO merges the team's
       domestic league schedule so we NEVER accidentally use "last 7 Champions League games only"!
     - Strictly deduplicates by match date (+ adjacent-day UTC midnight shift with identical score)
       so opponent-name differences between CSV and ESPN NEVER duplicate a match in 7G history!
     - Strictly sorts by exact UTC kickoff timestamp (YYYY-MM-DDTHH:MMZ) with zero out-of-order dates!
"""

import datetime as dt
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
import requests

from config import CUP_ONLY_AVG_GAP_DAYS, LeagueConfig, MAX_LATE_HT_MINUTE
from team_matcher import normalize_name

ESPN_SCOREBOARD_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/scoreboard"
ESPN_SUMMARY_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/summary"
ESPN_TEAM_SCHED_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/teams/{team_id}/schedule"
HEADERS = {"User-Agent": "HeadCoachScoutAgent/4.4 (+github-actions)"}


@dataclass
class LiveMatchEvent:
    event_id: str
    league: LeagueConfig
    kickoff_utc: str
    home_team_id: str
    away_team_id: str
    home_name: str
    away_name: str
    status_name: str
    status_state: str
    display_clock: str
    period: int
    is_upcoming: bool
    is_halftime_window: bool
    is_finished: bool
    lh: int
    la: int
    fth: int
    fta: int
    red_h: int = 0
    red_a: int = 0
    espn_odds_1x2: Optional[Tuple[float, float, float]] = None


def american_to_decimal(val) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip().upper()
    if not s or s in ("OFF", "N/A", "NONE", "-"):
        return None
    if s in ("EVEN", "EV", "PK"):
        return 2.00
    try:
        num = float(s.replace("+", ""))
    except ValueError:
        return None
    if 1.01 <= num <= 60.0 and not s.startswith("+") and not s.startswith("-"):
        return round(num, 2)
    if num >= 100.0:
        return round(1.0 + (num / 100.0), 2)
    if num <= -100.0:
        return round(1.0 + (100.0 / abs(num)), 2)
    return None


def extract_espn_1x2_odds(odds_list: Optional[List[Dict]]) -> Optional[Tuple[float, float, float]]:
    if not odds_list:
        return None
    for item in odds_list:
        if not isinstance(item, dict):
            continue
        h_obj = item.get("homeTeamOdds") or {}
        a_obj = item.get("awayTeamOdds") or {}
        d_obj = item.get("drawOdds") or {}
        oh = american_to_decimal(h_obj.get("moneyLine"))
        oa = american_to_decimal(a_obj.get("moneyLine"))
        od = american_to_decimal(d_obj.get("moneyLine")) or 0.0
        if oh and oa:
            return (oh, od, oa)

        ml = item.get("moneyline") or {}
        if isinstance(ml, dict) and ml:
            def _pick_ml(side_dict: Dict) -> Optional[float]:
                if not isinstance(side_dict, dict):
                    return None
                for k in ("close", "open", "current"):
                    sub = side_dict.get(k)
                    if isinstance(sub, dict) and sub.get("odds") is not None:
                        dec = american_to_decimal(sub.get("odds"))
                        if dec:
                            return dec
                return american_to_decimal(side_dict.get("odds"))

            oh2 = _pick_ml(ml.get("home") or {})
            oa2 = _pick_ml(ml.get("away") or {})
            od2 = _pick_ml(ml.get("draw") or {}) or 0.0
            if oh2 and oa2:
                return (oh2, od2, oa2)
    return None


def parse_espn_minute(clock_str: str) -> int:
    if not clock_str:
        return 0
    s = str(clock_str).strip().upper()
    if s == "HT":
        return 45
    m = re.match(r"(\d+)", s)
    return int(m.group(1)) if m else 0


def is_first_half_goal_clock(clock_str: str) -> bool:
    if not clock_str:
        return False
    base = parse_espn_minute(clock_str)
    return 0 < base <= 45


def _extract_ht_score_from_details(
    comp: Dict, home_id: str, away_id: str, cur_h: int, cur_a: int, is_exact_ht: bool
) -> Tuple[int, int, bool]:
    if is_exact_ht:
        return cur_h, cur_a, True
    if cur_h == 0 and cur_a == 0:
        return 0, 0, True

    details = comp.get("details") or []
    if not details:
        return cur_h, cur_a, False

    lh, la = 0, 0
    tot_h, tot_a = 0, 0
    for d in details:
        if not d.get("scoringPlay"):
            continue
        team_id = str((d.get("team") or {}).get("id", ""))
        clk = (d.get("clock") or {}).get("displayValue", "")
        if team_id == home_id:
            tot_h += 1
            if is_first_half_goal_clock(clk):
                lh += 1
        elif team_id == away_id:
            tot_a += 1
            if is_first_half_goal_clock(clk):
                la += 1

    if tot_h == cur_h and tot_a == cur_a:
        return lh, la, True
    return min(lh, cur_h), min(la, cur_a), False


def _extract_red_cards_1h(comp: Dict, home_id: str, away_id: str) -> Tuple[int, int]:
    rh, ra = 0, 0
    for d in (comp.get("details") or []):
        if not d.get("redCard"):
            continue
        clk = (d.get("clock") or {}).get("displayValue", "")
        if not is_first_half_goal_clock(clk):
            continue
        tid = str((d.get("team") or {}).get("id", ""))
        if tid == home_id:
            rh += 1
        elif tid == away_id:
            ra += 1
    return rh, ra


def _parse_stat_int(stats_list: List[Dict], names: Tuple[str, ...]) -> int:
    for st in stats_list:
        nm = str(st.get("name", "")).lower()
        if nm in names:
            try:
                return int(float(st.get("displayValue", 0)))
            except (ValueError, TypeError):
                return 0
    return 0


def fetch_event_summary(league_slug: str, event_id: str, timeout: int = 10) -> Optional[Dict]:
    try:
        resp = requests.get(
            ESPN_SUMMARY_URL.format(slug=league_slug),
            params={"event": event_id},
            headers=HEADERS,
            timeout=timeout,
        )
        if resp.status_code != 200:
            return None
        return resp.json()
    except Exception:
        return None


def fetch_event_live_stats(league_slug: str, event_id: str, timeout: int = 10) -> Dict[str, int]:
    out = {"shots_h": 0, "shots_a": 0, "sot_h": 0, "sot_a": 0, "corners_h": 0, "corners_a": 0}
    data = fetch_event_summary(league_slug, event_id, timeout=timeout)
    if not data:
        return out
    teams = (data.get("boxscore") or {}).get("teams") or []
    for idx, t_obj in enumerate(teams[:2]):
        side = str(t_obj.get("homeAway", "home" if idx == 0 else "away")).lower()
        st_list = t_obj.get("statistics") or []
        shots = _parse_stat_int(st_list, ("totalshots", "shots"))
        sot = _parse_stat_int(st_list, ("shotsontarget", "sot"))
        cor = _parse_stat_int(st_list, ("woncorners", "corners", "cornerkicks"))
        if side == "home":
            out["shots_h"], out["sot_h"], out["corners_h"] = shots, sot, cor
        else:
            out["shots_a"], out["sot_a"], out["corners_a"] = shots, sot, cor
    return out


def fetch_event_prematch_odds_espn(league_slug: str, event_id: str, timeout: int = 10) -> Optional[Tuple[float, float, float]]:
    data = fetch_event_summary(league_slug, event_id, timeout=timeout)
    if not data:
        return None
    return extract_espn_1x2_odds(data.get("pickcenter") or data.get("odds") or [])


def fetch_event_final_score(league_slug: str, event_id: str, timeout: int = 10) -> Optional[Tuple[int, int, bool]]:
    data = fetch_event_summary(league_slug, event_id, timeout=timeout)
    if not data:
        return None
    header = data.get("header") or {}
    comps = header.get("competitions") or []
    if not comps:
        return None
    comp = comps[0]
    st_type = ((comp.get("status") or {}).get("type") or {})
    st_state = str(st_type.get("state", ""))
    st_name = str(st_type.get("name", ""))
    is_fin = (st_state == "post") or (st_name in ("STATUS_FULL_TIME", "STATUS_FINAL", "STATUS_FINAL_AET", "STATUS_FINAL_PEN"))
    competitors = comp.get("competitors") or []
    if len(competitors) < 2:
        return None
    home_c = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0])
    away_c = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1])
    try:
        return int(home_c.get("score") or 0), int(away_c.get("score") or 0), is_fin
    except (ValueError, TypeError):
        return None


def parse_scoreboard_payload(payload: Dict, league: LeagueConfig) -> List[LiveMatchEvent]:
    events_out: List[LiveMatchEvent] = []
    for ev in (payload.get("events") or []):
        ev_id = str(ev.get("id", ""))
        comps = ev.get("competitions") or []
        if not comps:
            continue
        comp = comps[0]
        competitors = comp.get("competitors") or []
        if len(competitors) < 2:
            continue

        home_c = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0])
        away_c = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1])

        home_id = str(home_c.get("id") or (home_c.get("team") or {}).get("id", ""))
        away_id = str(away_c.get("id") or (away_c.get("team") or {}).get("id", ""))
        home_name = str((home_c.get("team") or {}).get("displayName", "Home"))
        away_name = str((away_c.get("team") or {}).get("displayName", "Away"))

        try:
            cur_h = int(home_c.get("score") or 0)
            cur_a = int(away_c.get("score") or 0)
        except (ValueError, TypeError):
            cur_h, cur_a = 0, 0

        status = comp.get("status") or ev.get("status") or {}
        st_type = status.get("type") or {}
        st_name = str(st_type.get("name", ""))
        st_state = str(st_type.get("state", ""))
        short_det = str(st_type.get("shortDetail", "")).upper()
        disp_clock = str(status.get("displayClock", ""))
        period = int(status.get("period") or 0)

        is_upcoming = (st_state == "pre") or (st_name == "STATUS_SCHEDULED")
        is_exact_ht = (st_name == "STATUS_HALFTIME") or (short_det == "HT") or (disp_clock.upper() == "HT")
        minute_val = parse_espn_minute(disp_clock)
        is_early_2h = (st_state == "in") and (period == 2) and (45 <= minute_val <= MAX_LATE_HT_MINUTE)
        is_ht_window = is_exact_ht or is_early_2h
        is_finished = (st_state == "post") or (st_name in ("STATUS_FULL_TIME", "STATUS_FINAL", "STATUS_FINAL_AET", "STATUS_FINAL_PEN"))

        lh, la, _ = _extract_ht_score_from_details(comp, home_id, away_id, cur_h, cur_a, is_exact_ht)
        rh, ra = _extract_red_cards_1h(comp, home_id, away_id)
        espn_odds = extract_espn_1x2_odds(comp.get("odds"))

        events_out.append(LiveMatchEvent(
            event_id=ev_id,
            league=league,
            kickoff_utc=str(ev.get("date", "")),
            home_team_id=home_id,
            away_team_id=away_id,
            home_name=home_name,
            away_name=away_name,
            status_name=st_name,
            status_state=st_state,
            display_clock=disp_clock or short_det,
            period=period,
            is_upcoming=is_upcoming,
            is_halftime_window=is_ht_window,
            is_finished=is_finished,
            lh=lh,
            la=la,
            fth=cur_h,
            fta=cur_a,
            red_h=rh,
            red_a=ra,
            espn_odds_1x2=espn_odds,
        ))
    return events_out


def fetch_league_scoreboard(league: LeagueConfig, date_yyyymmdd: Optional[str] = None, timeout: int = 12) -> List[LiveMatchEvent]:
    params = {}
    if date_yyyymmdd:
        params["dates"] = date_yyyymmdd
    try:
        resp = requests.get(
            ESPN_SCOREBOARD_URL.format(slug=league.espn_slug),
            params=params,
            headers=HEADERS,
            timeout=timeout,
        )
        if resp.status_code != 200:
            return []
        return parse_scoreboard_payload(resp.json(), league)
    except Exception as e:
        print(f"[ESPN WARN] Failed fetching {league.code} ({league.espn_slug}): {e}")
        return []


def _parse_iso_date(d_str: str) -> Optional[dt.date]:
    if not d_str or len(str(d_str)) < 10:
        return None
    try:
        return dt.date.fromisoformat(str(d_str)[:10])
    except ValueError:
        return None


def _score_tuple(g: Dict) -> Tuple[int, int, int, int]:
    try:
        return (
            int(g.get("hts", 0)),
            int(g.get("htc", 0)),
            int(g.get("fts", 0)),
            int(g.get("ftc", 0)),
        )
    except (ValueError, TypeError):
        return (0, 0, 0, 0)


def _has_real_kickoff_time(ko_str: str) -> bool:
    s = str(ko_str or "").strip()
    return len(s) >= 16 and not s.endswith("T00:00:00Z") and not s.endswith("T00:00Z")


def _merge_two_game_records(prev: Dict, inc: Dict) -> Dict:
    """Merges duplicate records of the same match, keeping the richest verified fields."""
    merged = dict(prev)

    prev_ko = str(prev.get("kickoff_utc", ""))
    inc_ko = str(inc.get("kickoff_utc", ""))
    if _has_real_kickoff_time(inc_ko) and not _has_real_kickoff_time(prev_ko):
        merged["kickoff_utc"] = inc_ko
        merged["date"] = inc_ko[:10]
    elif len(inc_ko) > len(prev_ko):
        merged["kickoff_utc"] = inc_ko

    if float(inc.get("own_odds", 0) or 0) > 1.0 and float(prev.get("own_odds", 0) or 0) <= 1.0:
        merged["own_odds"] = inc["own_odds"]

    prev_comp = str(prev.get("comp", "") or "").strip()
    inc_comp = str(inc.get("comp", "") or "").strip()
    if inc_comp and (not prev_comp or prev_comp.lower() == "all"):
        merged["comp"] = inc_comp

    if int(inc.get("cor_ft", 0) or 0) > 0 and int(prev.get("cor_ft", 0) or 0) <= 0:
        merged["cor_ft"] = inc["cor_ft"]

    if str(inc.get("id", "")).startswith("espn_") and not str(prev.get("id", "")).startswith("espn_"):
        merged["id"] = inc["id"]

    if len(str(inc.get("opp", ""))) > len(str(prev.get("opp", ""))):
        merged["opp"] = inc["opp"]

    return merged


def merge_and_sort_team_games(existing: List[Dict], incoming: List[Dict], max_keep: int = 12) -> List[Dict]:
    """
    Strictly deduplicates a team's match history so CSV + ESPN merges NEVER produce duplicates!
      1. Same calendar date (`date`): A professional team never plays 2 official matches on the same day,
         so opponent spelling differences (e.g. 'Hoffenheim' vs 'TSG Hoffenheim') ALWAYS merge cleanly!
      2. Adjacent calendar date (±1 day) with identical scoreline & home/away flag: Catches late-night
         UTC-vs-local midnight shifts between CSV dates and ESPN UTC timestamps!
      3. Strictly sorts chronologically by (date, kickoff_utc, id) ascending (oldest -> newest).
    """
    by_date: Dict[str, Dict] = {}
    for g in list(existing) + list(incoming):
        d_iso = str(g.get("date", ""))[:10]
        if not _parse_iso_date(d_iso):
            continue
        rec = dict(g)
        rec["date"] = d_iso
        rec.setdefault("kickoff_utc", f"{d_iso}T00:00:00Z")

        prev = by_date.get(d_iso)
        if prev is None:
            by_date[d_iso] = rec
        else:
            by_date[d_iso] = _merge_two_game_records(prev, rec)

    ordered = sorted(
        by_date.values(),
        key=lambda x: (str(x.get("date", "")), str(x.get("kickoff_utc", "")), str(x.get("id", ""))),
    )

    # Pass 2: Collapse ±1 day UTC midnight shifts with identical scoreline & home/away
    deduped: List[Dict] = []
    for rec in ordered:
        if deduped:
            last = deduped[-1]
            d_last = _parse_iso_date(last.get("date", ""))
            d_cur = _parse_iso_date(rec.get("date", ""))
            if d_last is not None and d_cur is not None and abs((d_cur - d_last).days) == 1:
                same_score = (_score_tuple(last) == _score_tuple(rec))
                same_ha = (bool(last.get("is_home")) == bool(rec.get("is_home")))
                o1 = normalize_name(str(last.get("opp", "")))
                o2 = normalize_name(str(rec.get("opp", "")))
                opp_similar = (not o1) or (not o2) or (o1 == o2) or (o1 in o2) or (o2 in o1)
                if same_score and (same_ha or opp_similar):
                    deduped[-1] = _merge_two_game_records(last, rec)
                    continue
        deduped.append(rec)

    deduped.sort(
        key=lambda x: (str(x.get("date", "")), str(x.get("kickoff_utc", "")), str(x.get("id", "")))
    )
    return deduped[-max_keep:]


def is_cup_only_sparse_history(games_chron: List[Dict], cup_code_or_slug: str) -> bool:
    """
    Detects if a team's last 7 games accidentally contain ONLY UEFA Cup (UCL/UEL/UECL) fixtures
    instead of their true overall recent matches (League + Cup)!
    Two independent checks:
      1. If >= 5 games are tagged with the same cup code/slug and ZERO domestic games appear; OR
      2. If average gap between the last 7 games is >= 11.5 days (typical UCL matches are spaced 14-21 days apart,
         whereas overall team matches happen every 3.5-7 days!).
    """
    recent = games_chron[-7:]
    if len(recent) < 5:
        return False

    cup_norm = str(cup_code_or_slug or "").lower()
    comps = [str(g.get("comp", "")).lower() for g in recent if g.get("comp")]
    if len(comps) >= 5 and cup_norm and all((cup_norm in c or c in cup_norm) for c in comps):
        return True

    dates = [_parse_iso_date(g.get("date", "")) for g in recent]
    valid_dates = [d for d in dates if d is not None]
    if len(valid_dates) >= 5:
        span_days = (valid_dates[-1] - valid_dates[0]).days
        avg_gap = span_days / max(1, len(valid_dates) - 1)
        if avg_gap >= CUP_ONLY_AVG_GAP_DAYS:
            return True
    return False


def parse_team_schedule_completed(
    payload: Dict,
    team_id: str,
    default_comp: str = "",
    max_games: int = 9,
    summary_fetcher=None,
    before_date_iso: Optional[str] = None,
) -> List[Dict]:
    """
    Parses completed games from ESPN `/teams/{id}/schedule` into strictly chronological dicts
    (oldest -> newest) with VERIFIED HT & FT scores.
    Excludes any match on/after `before_date_iso` if specified (so today's live game isn't included!).
    """
    completed_raw = []
    for ev in (payload.get("events") or []):
        dt_iso = str(ev.get("date", ""))
        if before_date_iso and dt_iso[:10] > before_date_iso:
            continue
        comps = ev.get("competitions") or []
        if not comps:
            continue
        comp = comps[0]
        st_type = ((comp.get("status") or {}).get("type") or {})
        st_state = str(st_type.get("state", ""))
        st_name = str(st_type.get("name", ""))
        if not (st_state == "post" or st_name in ("STATUS_FULL_TIME", "STATUS_FINAL")):
            continue
        completed_raw.append((dt_iso, str(ev.get("id", "")), ev, comp))

    completed_raw.sort(key=lambda x: x[0])
    recent_candidates = completed_raw[-(max_games + 3):]

    out: List[Dict] = []
    for dt_iso, ev_id, ev, comp in recent_candidates:
        competitors = comp.get("competitors") or []
        if len(competitors) < 2:
            continue
        home_c = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0])
        away_c = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1])
        h_id = str(home_c.get("id") or (home_c.get("team") or {}).get("id", ""))
        a_id = str(away_c.get("id") or (away_c.get("team") or {}).get("id", ""))
        if str(team_id) not in (h_id, a_id):
            continue

        def _score_val(c_obj: Dict) -> Optional[int]:
            sc = c_obj.get("score")
            if isinstance(sc, dict):
                sc = sc.get("value") if sc.get("value") is not None else sc.get("displayValue")
            try:
                return int(float(sc))
            except (ValueError, TypeError):
                return None

        fth = _score_val(home_c)
        fta = _score_val(away_c)
        if fth is None or fta is None:
            continue

        lh, la, verified = _extract_ht_score_from_details(comp, h_id, a_id, fth, fta, False)
        ev_slug = ((ev.get("league") or {}).get("slug")) or default_comp or "all"

        if (not verified) and summary_fetcher is not None:
            summ = summary_fetcher(ev_slug, ev_id)
            if summ:
                s_comp = ((summ.get("header") or {}).get("competitions") or [{}])[0]
                lh2, la2, v2 = _extract_ht_score_from_details(s_comp, h_id, a_id, fth, fta, False)
                if not v2:
                    ke = summ.get("keyEvents") or []
                    lh_k = la_k = th_k = ta_k = 0
                    for k_ev in ke:
                        if not k_ev.get("scoringPlay"):
                            continue
                        tid = str((k_ev.get("team") or {}).get("id", ""))
                        clk = (k_ev.get("clock") or {}).get("displayValue", "")
                        if tid == h_id:
                            th_k += 1
                            if is_first_half_goal_clock(clk):
                                lh_k += 1
                        elif tid == a_id:
                            ta_k += 1
                            if is_first_half_goal_clock(clk):
                                la_k += 1
                    if th_k == fth and ta_k == fta:
                        lh2, la2, v2 = lh_k, la_k, True
                if v2:
                    lh, la, verified = lh2, la2, True

        if not verified:
            continue

        is_home = (str(team_id) == h_id)
        opp_name = str(((away_c if is_home else home_c).get("team") or {}).get("displayName", "Opp"))
        out.append({
            "id": f"espn_sched_{ev_id}",
            "date": dt_iso[:10],
            "kickoff_utc": dt_iso,
            "comp": ev_slug,
            "opp": opp_name,
            "is_home": is_home,
            "hts": lh if is_home else la,
            "htc": la if is_home else lh,
            "fts": fth if is_home else fta,
            "ftc": fta if is_home else fth,
            "own_odds": 0.0,
            "cor_ft": 0,
        })

    return merge_and_sort_team_games([], out, max_keep=max_games)


def fetch_team_overall_recent_games_espn(
    current_league_slug: str,
    team_id: str,
    domestic_slug: Optional[str] = None,
    is_cup_match: bool = False,
    max_games: int = 10,
    timeout: int = 10,
) -> Tuple[List[Dict], bool]:
    """
    Fetches a team's TRUE OVERALL last 7-10 completed matches across ALL competitions!
    - Always fetches `all` first (overall across league + UCL/UEL + domestic cups).
    - For UEFA Cup matches (UCL/UEL/UECL), ALSO merges `domestic_slug` (if known) + `current_league_slug`
      so we NEVER fall into the "last 7 Champions League games only" trap!
    Returns (merged_chronological_games, espn_fetch_succeeded).
    """
    if not team_id:
        return [], False

    slugs_to_query: List[str] = ["all"]
    if domestic_slug and domestic_slug not in slugs_to_query:
        slugs_to_query.append(domestic_slug)
    if current_league_slug and current_league_slug not in slugs_to_query:
        slugs_to_query.append(current_league_slug)

    merged: List[Dict] = []
    any_ok = False

    for slug_try in slugs_to_query:
        if slug_try != "all" and len(merged) >= 7 and (
            (not is_cup_match) or (not is_cup_only_sparse_history(merged, current_league_slug))
        ):
            break
        try:
            resp = requests.get(
                ESPN_TEAM_SCHED_URL.format(slug=slug_try, team_id=team_id),
                headers=HEADERS,
                timeout=timeout,
            )
            if resp.status_code != 200:
                continue
            any_ok = True
            fallback_slug = domestic_slug or current_league_slug
            parsed = parse_team_schedule_completed(
                resp.json(),
                team_id=team_id,
                default_comp=slug_try,
                max_games=max_games,
                summary_fetcher=lambda s, eid: fetch_event_summary(
                    s if (s and s != "all") else fallback_slug, eid, timeout=8
                ),
            )
            if parsed:
                merged = merge_and_sort_team_games(merged, parsed, max_keep=max_games)
        except Exception:
            continue

    return merged, any_ok
