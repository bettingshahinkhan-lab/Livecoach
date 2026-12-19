"""
Telegram Bot Alert, Full-Time Settlement, Win-Rate & Daily 24h Report Notifier (v4.6 English Pro — HTML)
- 100% clean, structured English with explicit Iran Standard Time (IRST, UTC+03:30)
- Simplified target market line: "Over 0.5"
- Attaches persistent 4-button bottom menu keyboard (Won Matches / Lost Matches / Win Rate / Finance)
  with automatic fallback if chat_id is a broadcast channel
- Daily 24h Report formatter (00:00 IRST) with flat 1u @ 1.30 odds profit math
"""

import datetime as dt
import html
from typing import Dict, List, Optional, Tuple
import requests

from engine_v46 import AnalysisOutput

TELEGRAM_SEND_URL = "https://api.telegram.org/bot{token}/sendMessage"
IRST = dt.timezone(dt.timedelta(hours=3, minutes=30))

MAIN_MENU_KEYBOARD = {
    "keyboard": [
        [{"text": "✅ Won Matches"}, {"text": "❌ Lost Matches"}],
        [{"text": "📊 Win Rate"}, {"text": "💰 Finance"}],
    ],
    "resize_keyboard": True,
    "is_persistent": True,
}

TIER_LABELS_EN = {
    1: "Elite (~1.4)",
    2: "Strong (~1.8)",
    3: "Mid (~2.5)",
    4: "Weak (3.5+)",
}

LIGHT_BADGES_EN = {
    "TITANIUM_DUAL": "💎 TITANIUM DUAL",
    "TITANIUM":      "💎 TITANIUM",
    "DUAL_GREEN":    "🟢 DUAL GREEN",
    "SUPER_GOLD":    "🌟 SUPER GOLD",
    "GOLD":          "🟡 GOLD",
    "ENTRY":         "⚪ ENTRY",
    "RED_SHIELD":    "⛔ RED SHIELD (NO BET)",
    "STANDBY":       "⏸ STANDBY",
}

TAB_TIER_EN = {
    "TITANIUM":   "💎 TITANIUM",
    "SUPER_GOLD": "🌟 SUPER GOLD",
    "GOLD":       "🟡 GOLD",
    "ENTRY":      "⚪ ENTRY",
    "NO_BET":     "⛔ NO BET",
    "STANDBY":    "⏸ STANDBY",
}

LEAGUE_NAMES_EN = {
    "E0": "Premier League",
    "E1": "Championship",
    "E2": "League One",
    "E3": "League Two",
    "EC": "National League",
    "D1": "Bundesliga",
    "D2": "2. Bundesliga",
    "I1": "Serie A",
    "I2": "Serie B",
    "SP1": "La Liga",
    "SP2": "Segunda Division",
    "F1": "Ligue 1",
    "F2": "Ligue 2",
    "N1": "Eredivisie",
    "N2": "Eerste Divisie",
    "P1": "Primeira Liga",
    "B1": "Belgian Pro League",
    "T1": "Turkish Super Lig",
    "G1": "Greek Super League",
    "SC0": "Scottish Premiership",
    "SC1": "Scottish Championship",
    "AUT": "Austrian Bundesliga",
    "SUI": "Swiss Super League",
    "DEN": "Danish Superliga",
    "SWE": "Swedish Allsvenskan",
    "NOR": "Norwegian Eliteserien",
    "POL": "Polish Ekstraklasa",
    "CZE": "Czech First League",
    "ROU": "Romanian Liga 1",
    "CRO": "Croatian HNL",
    "SRB": "Serbian SuperLiga",
    "RUS": "Russian Premier League",
    "UKR": "Ukrainian Premier League",
    "UCL": "UEFA Champions League",
    "UEL": "UEFA Europa League",
    "UECL": "UEFA Conference League",
    "KSA": "Saudi Pro League",
    "JPN": "J1 League",
    "KOR": "K League 1",
    "AUS": "A-League",
    "CHN": "Chinese Super League",
    "IND": "Indian Super League",
    "RSA": "South African PSL",
    "MLS": "MLS",
    "MEX": "Liga MX",
    "BRA": "Brasileirao Serie A",
    "ARG": "Argentine Primera",
    "COL": "Colombian Primera A",
    "CHI": "Chilean Primera",
    "URU": "Uruguayan Primera",
    "PER": "Peruvian Liga 1",
    "ECU": "Ecuadorian LigaPro",
    "EGY": "Egyptian Premier League",
    "MAR": "Moroccan Botola Pro",
    "QAT": "Qatar Stars League",
    "UAE": "UAE Pro League",
    "FAC": "FA Cup",
    "EFL": "EFL Cup",
    "CDR": "Copa del Rey",
    "DFB": "DFB-Pokal",
    "COP": "Coppa Italia",
    "CDF": "Coupe de France",
}


def now_irst_str(ref_utc: Optional[dt.datetime] = None) -> str:
    t = ref_utc or dt.datetime.now(dt.timezone.utc)
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return t.astimezone(IRST).strftime("%Y-%m-%d %H:%M IRST")


def resolve_league_en(league_code: str = "", fallback_name: str = "") -> str:
    code = str(league_code or "").strip().upper()
    if code in LEAGUE_NAMES_EN:
        return f"{LEAGUE_NAMES_EN[code]} ({code})"
    if fallback_name and fallback_name.isascii():
        return fallback_name
    return code or "Football"


def light_badge(grade: str) -> str:
    return LIGHT_BADGES_EN.get(str(grade), str(grade))


def tab_tier_badge(tier: str) -> str:
    return TAB_TIER_EN.get(str(tier), str(tier))


def _fmt_stat(t: Tuple[int, int, float]) -> str:
    w, n, pct = t
    return f"{w}/{n} ({pct:.1f}%)" if n > 0 else "0/0 (—)"


def _fmt_profit(w: int, n: int, odds: float = 1.30) -> Tuple[float, float]:
    l = n - w
    profit = round(w * (odds - 1.0) - l * 1.0, 2)
    roi = round((profit / n) * 100.0, 1) if n > 0 else 0.0
    return profit, roi


def format_match_alert_html(
    res: AnalysisOutput,
    league_name_fa: str = "",
    clock_str: str = "HT",
    odds_source: str = "espn_closing_prematch",
    home_7g_range: str = "",
    away_7g_range: str = "",
    opening_oh: float = 0.0,
    opening_oa: float = 0.0,
    is_demo: bool = False,
    league_code: str = "",
    now_utc: Optional[dt.datetime] = None,
) -> str:
    h_name = html.escape(res.home_name)
    a_name = html.escape(res.away_name)
    lg_en = html.escape(resolve_league_en(league_code, league_name_fa))
    clk = html.escape(clock_str or "HT")
    src_lbl = "ESPN" if "espn" in odds_source else "Sharp API"
    badge = light_badge(res.signal_grade)
    ts_str = now_irst_str(now_utc)

    demo_banner = "🧪 <b>[DEMO ALERT]</b>\n" if is_demo else ""

    lines = [
        f"{demo_banner}🚦 <b>ENTRY: {html.escape(badge)}</b>",
        f"🏆 <b>{lg_en}</b>  |  ⏱ <code>{clk}</code>",
        f"🕒 <code>{ts_str}</code>",
        f"⚽ <b>{h_name}  {res.lh} - {res.la}  {a_name}</b>",
        f"📊 Pre-Match Odds ({src_lbl}): <code>{res.oh:.2f} / {res.oa:.2f}</code>  |  Tempo: <code>{res.inv_sum:.3f}</code>",
    ]

    if opening_oh > 1.01 and opening_oa > 1.01 and (abs(opening_oh - res.oh) >= 0.08 or abs(opening_oa - res.oa) >= 0.30):
        lines.append(
            f"📉 Odds Move: <code>{opening_oh:.2f}/{opening_oa:.2f}</code> ➔ <code>{res.oh:.2f}/{res.oa:.2f}</code>"
        )

    if (res.shots_h + res.shots_a) > 0 or (res.corners_h + res.corners_a) > 0:
        lines.append(
            f"🔥 1H Stats: Shots <code>{res.shots_h}-{res.shots_a}</code> "
            f"(SOT <code>{res.sot_h}-{res.sot_a}</code>)  |  "
            f"Corners <code>{res.corners_h}-{res.corners_a}</code>"
            + (f"  |  🟥 Red <code>{res.red_h}-{res.red_a}</code>" if (res.red_h + res.red_a) > 0 else "")
        )

    lines.append("━━━━━━━━━━━━━━━━━━")
    lines.append("🎯 <b>Over 0.5</b>")
    if res.o15_diamond:
        lines.append("💠 <b>O1.5 Diamond (26/26):</b> Over 1.5")

    dg_txt = " + ".join(res.dg_rules[:4]) if res.dg_rules else ""
    grt_txt = " + ".join(res.grt_rules[:4]) if res.grt_rules else ""
    g_txt = " + ".join(res.g_reasons) if res.g_reasons else "—"
    t_txt = " + ".join(res.red_shields) if res.red_shields else "Clean ✅"

    sh_line = f"• 5G Engine: <b>{tab_tier_badge(res.sh_tier)}</b>" + (f" (<code>{dg_txt}</code>)" if dg_txt else "")
    gr_line = f"• {res.window_games}G Engine: <b>{tab_tier_badge(res.gr_tier)}</b>" + (f" (<code>{grt_txt}</code>)" if grt_txt else "")
    lines.append(sh_line)
    lines.append(gr_line)
    lines.append(f"• 7G Reasons ({len(res.g_reasons)}/8): <code>{g_txt}</code>  |  Red Shield: <code>{t_txt}</code>")

    ht_lbl = TIER_LABELS_EN.get(res.home_power_tier, "Auto")
    at_lbl = TIER_LABELS_EN.get(res.away_power_tier, "Auto")
    lines.append(
        f"🧬 {res.window_games * 2}G Rhythm: O2.5=<code>{res.c7_o25}</code> | O3.5=<code>{res.c7_o35}</code> | "
        f"2H-0G=<code>{res.c7_z00}</code> | Composure=<code>{res.fav_composure_pct:.0f}%</code>"
    )
    if home_7g_range or away_7g_range:
        lines.append(
            f"📅 7G Window: H <code>{html.escape(home_7g_range)}</code> | A <code>{html.escape(away_7g_range)}</code>"
        )
    lines.append(f"⚖️ Power Class: {ht_lbl} 🆚 {at_lbl}")

    lines.append("━━━━━━━━━━━━━━━━━━")
    lines.append(
        f"💰 <b>+EV Gate:</b> Min <b>{res.min_ev_odds_o05:.2f}+</b> "
        f"(Fair <code>{res.fair_odds_o05:.2f}</code> • Prob <code>{res.realistic_prob_pct:.1f}%</code>)"
    )
    lines.append("📡 <i>Auto-tracking to FT &amp; CSV archive active.</i>")
    return "\n".join(lines)


def format_ft_settlement_html(
    settled_rec: Dict,
    stats: Dict[str, Tuple[int, int, float]],
    is_demo: bool = False,
    now_utc: Optional[dt.datetime] = None,
) -> str:
    h_name = html.escape(str(settled_rec.get("home_name", "")))
    a_name = html.escape(str(settled_rec.get("away_name", "")))
    lg_en = html.escape(
        resolve_league_en(
            str(settled_rec.get("league_code", "")),
            str(settled_rec.get("league_name_fa", "")),
        )
    )
    lh, la = settled_rec.get("lh", 0), settled_rec.get("la", 0)
    fth, fta = settled_rec.get("fth", 0), settled_rec.get("fta", 0)
    g2h = settled_rec.get("g2h", 0)
    won = bool(settled_rec.get("o05_win"))
    grade = str(settled_rec.get("signal_grade", ""))
    sh_tier = str(settled_rec.get("sh_tier", ""))
    gr_tier = str(settled_rec.get("gr_tier", ""))
    dg_rules = settled_rec.get("dg_rules") or []
    grt_rules = settled_rec.get("grt_rules") or []
    g_reasons = settled_rec.get("g_reasons") or []
    ts_str = now_irst_str(now_utc)

    demo_banner = "🧪 <b>[DEMO FT SETTLEMENT]</b>\n" if is_demo else ""
    res_badge = "✅ <b>WIN</b>" if won else "❌ <b>LOSS</b>"

    dg_tag = f" [{'+'.join(dg_rules[:3])}]" if dg_rules else ""
    grt_tag = f" [{'+'.join(grt_rules[:3])}]" if grt_rules else (f" [{'+'.join(g_reasons[:3])}]" if g_reasons else "")

    lines = [
        f"{demo_banner}🏁 <b>FULL TIME (FT)</b> — {res_badge}",
        f"🏆 <b>{lg_en}</b>  |  🕒 <code>{ts_str}</code>",
        f"⚽ <b>{h_name}  {fth} - {fta}  {a_name}</b>",
        f"📌 HT: <code>{lh}-{la}</code> ➔ FT: <code>{fth}-{fta}</code>  |  2H Goals: <b>+{g2h}</b>",
        f"🎯 <b>Over 0.5</b>  |  Odds: <code>{float(settled_rec.get('oh', 0)):.2f} / {float(settled_rec.get('oa', 0)):.2f}</code>",
        "━━━━━━━━━━━━━━━━━━",
        f"🚦 <b>Entry Light:</b> {html.escape(light_badge(grade))}",
        f"   ├ 5G Engine: <code>{sh_tier}{dg_tag}</code>",
        f"   └ 7G Engine: <code>{gr_tier}{grt_tag}</code>",
    ]
    if settled_rec.get("o15_diamond"):
        o15_b = "✅ WIN" if settled_rec.get("o15_win") else "❌ LOSS"
        lines.append(f"💠 O1.5 Diamond Result: <b>{o15_b}</b>")

    lines.extend([
        "━━━━━━━━━━━━━━━━━━",
        "📊 <b>Channel Live Win Rate (All Lights):</b>",
        f"🎯 <b>All Over 0.5 Confirmed:</b> <b>{_fmt_stat(stats['all_over_confirmed'])}</b>",
        f"• 💎 Titanium (DG / GRT): <b>{_fmt_stat(stats['titanium_any'])}</b>",
        f"• 🟢 Dual Green: <code>{_fmt_stat(stats['light_dual_green'])}</code>",
        f"• 🌟 Super Gold: <code>{_fmt_stat(stats['light_super_gold'])}</code>",
        f"• 🟡 Gold: <code>{_fmt_stat(stats['light_gold'])}</code>",
        f"• ⚪ Entry: <code>{_fmt_stat(stats['light_entry'])}</code>",
        "━━━━━━━━━━━━━━━━━━",
        f"📈 5G Total: <code>{_fmt_stat(stats['sh_confirmed'])}</code>  |  🔥 7G Total: <code>{_fmt_stat(stats['gr_confirmed'])}</code>",
        f"⛔ Red Shield: <code>{_fmt_stat(stats['red_shields'])}</code>  |  🗂 CSV Archive: <b>{stats['total_collected'][1]}</b> matches",
    ])
    return "\n".join(lines)


def format_stats_report_html(
    stats: Dict[str, Tuple[int, int, float]],
    teams_count: int,
    pending_count: int,
    now_utc: Optional[dt.datetime] = None,
) -> str:
    ts_str = now_irst_str(now_utc)
    aw, an, _ = stats["all_over_confirmed"]
    prof_all, roi_all = _fmt_profit(aw, an, 1.30)

    lines = [
        "📊 <b>LIVE WIN-RATE REPORT — HEAD COACH v4.6 Pro</b>",
        f"🕒 <code>{ts_str}</code>",
        f"📚 Team DB (7G): <b>{teams_count}</b> teams  |  ⏳ Pending FT: <b>{pending_count}</b>",
        f"🗂 Total CSV Archive: <b>{stats['total_collected'][1]}</b> (Base 2H O0.5: <code>{_fmt_stat(stats['total_collected'])}</code>)",
        "━━━━━━━━━━━━━━━━━━",
        f"🎯 <b>All Over 0.5 Confirmed:</b> <b>{_fmt_stat(stats['all_over_confirmed'])}</b>",
        f"   • 💎 Titanium Dual (DG+GRT): <code>{_fmt_stat(stats['light_titanium_dual'])}</code>",
        f"   • 💎 Titanium (Any): <b>{_fmt_stat(stats['titanium_any'])}</b>",
        f"   • 🟢 Dual Green: <code>{_fmt_stat(stats['light_dual_green'])}</code>",
        f"   • 🌟 Super Gold: <code>{_fmt_stat(stats['light_super_gold'])}</code>",
        f"   • 🟡 Gold: <code>{_fmt_stat(stats['light_gold'])}</code>",
        f"   • ⚪ Entry: <code>{_fmt_stat(stats['light_entry'])}</code>",
        "━━━━━━━━━━━━━━━━━━",
        f"📈 <b>5G Engine Breakdown:</b> <b>{_fmt_stat(stats['sh_confirmed'])}</b>",
        f"   ├ 💎 Titanium (DG00-15): <code>{_fmt_stat(stats['sh_titanium'])}</code>",
        f"   ├ 🌟 Super Gold: <code>{_fmt_stat(stats['sh_super_gold'])}</code>",
        f"   ├ 🟡 Gold: <code>{_fmt_stat(stats['sh_gold'])}</code>",
        f"   ├ ⚪ Entry: <code>{_fmt_stat(stats['sh_entry'])}</code>",
        f"   └ 💠 O1.5 Diamond: <code>{_fmt_stat(stats['o15_diamond'])}</code>",
        "━━━━━━━━━━━━━━━━━━",
        f"🔥 <b>7G Engine Breakdown:</b> <b>{_fmt_stat(stats['gr_confirmed'])}</b>",
        f"   ├ 💎 Titanium (GRT01-09): <code>{_fmt_stat(stats['gr_titanium'])}</code>",
        f"   ├ 🌟 Super Gold: <code>{_fmt_stat(stats['gr_super_gold'])}</code>",
        f"   ├ 🟡 Gold: <code>{_fmt_stat(stats['gr_gold'])}</code>",
        f"   └ ⚪ Entry: <code>{_fmt_stat(stats['gr_entry'])}</code>",
        "━━━━━━━━━━━━━━━━━━",
        f"💰 <b>Flat Stake Profit (@1.30):</b> <b>{prof_all:+.2f}u</b> (<code>{roi_all:+.1f}%</code> ROI)",
        f"⛔ <b>Red Shields (NO BET):</b> <code>{_fmt_stat(stats['red_shields'])}</code>",
    ]
    return "\n".join(lines)


def format_daily_24h_report_html(
    report_irst_date: str,
    day_summary: Dict,
    overall_summary: Dict,
    odds: float = 1.30,
    now_utc: Optional[dt.datetime] = None,
) -> str:
    """Formats the automated 00:00 IRST Daily 24h Report with Win Rate & Flat-Stake Profit @ 1.30."""
    ts_str = now_irst_str(now_utc)
    dw, dn = day_summary["all_w"], day_summary["all_n"]
    dl = dn - dw
    d_wr = (dw / dn * 100.0) if dn else 0.0
    d_prof, d_roi = _fmt_profit(dw, dn, odds)

    d45_w, d45_n = day_summary["v45_w"], day_summary["v45_n"]
    d45_l = d45_n - d45_w
    d45_wr = (d45_w / d45_n * 100.0) if d45_n else 0.0
    d45_prof, d45_roi = _fmt_profit(d45_w, d45_n, odds)

    ow, on = overall_summary["all_w"], overall_summary["all_n"]
    o_wr = (ow / on * 100.0) if on else 0.0
    o_prof, o_roi = _fmt_profit(ow, on, odds)

    o45_w, o45_n = overall_summary["v45_w"], overall_summary["v45_n"]
    o45_wr = (o45_w / o45_n * 100.0) if o45_n else 0.0
    o45_prof, o45_roi = _fmt_profit(o45_w, o45_n, odds)

    lines = [
        f"🌙 <b>DAILY 24H REPORT — {html.escape(report_irst_date)} (IRST)</b>",
        f"🕒 <code>{ts_str}</code>  |  🎯 <b>Over 0.5</b>  |  Flat 1u @ <b>{odds:.2f}</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]

    if dn == 0:
        lines.append("📭 No confirmed Over 0.5 signals settled in the last 24 hours.")
    else:
        lines.extend([
            "🛡 <b>v4.5 Dual-Gate Sniper (24h):</b>",
            f"• Record: <b>{d45_w}W - {d45_l}L</b> ({d45_n} bets)  |  Win Rate: <b>{d45_wr:.1f}%</b>",
            f"• Profit (@{odds:.2f}): <b>{d45_prof:+.2f}u</b> (<code>{d45_roi:+.1f}%</code> ROI)",
            "",
            "📋 <b>All Channel Confirmed (24h):</b>",
            f"• Record: <b>{dw}W - {dl}L</b> ({dn} bets)  |  Win Rate: <b>{d_wr:.1f}%</b>",
            f"• Profit (@{odds:.2f}): <b>{d_prof:+.2f}u</b> (<code>{d_roi:+.1f}%</code> ROI)",
        ])

        by_light: Dict[str, List[int]] = day_summary.get("by_light") or {}
        if by_light:
            lines.append("━━━━━━━━━━━━━━━━━━")
            lines.append("🚦 <b>24h Breakdown by Light:</b>")
            for light_key in ("TITANIUM_DUAL", "TITANIUM", "DUAL_GREEN", "SUPER_GOLD", "GOLD", "ENTRY"):
                if light_key in by_light and by_light[light_key][1] > 0:
                    lw, ln = by_light[light_key]
                    lpct = (lw / ln * 100.0) if ln else 0.0
                    lines.append(f"• {light_badge(light_key)}: <code>{lw}/{ln} ({lpct:.1f}%)</code>")

    lines.extend([
        "━━━━━━━━━━━━━━━━━━",
        "📈 <b>All-Time Channel Totals:</b>",
        f"• 🛡 v4.5 Sniper: <b>{o45_w}/{o45_n} ({o45_wr:.1f}%)</b>  |  <b>{o45_prof:+.2f}u</b> (<code>{o45_roi:+.1f}%</code>)",
        f"• 📋 All Confirmed: <b>{ow}/{on} ({o_wr:.1f}%)</b>  |  <b>{o_prof:+.2f}u</b> (<code>{o_roi:+.1f}%</code>)",
    ])
    return "\n".join(lines)


def send_telegram_message(
    bot_token: str,
    chat_id: str,
    text_html: str,
    timeout: int = 12,
    reply_markup: Optional[Dict] = None,
) -> bool:
    if not bot_token or not chat_id:
        print("[TELEGRAM] Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID — printing locally:")
        print(text_html)
        return False
    payload: Dict = {
        "chat_id": chat_id,
        "text": text_html,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup

    try:
        resp = requests.post(
            TELEGRAM_SEND_URL.format(token=bot_token),
            json=payload,
            timeout=timeout,
        )
        if resp.status_code == 200 and (resp.json().get("ok") is True):
            return True
        if reply_markup is not None and resp.status_code == 400:
            payload.pop("reply_markup", None)
            resp2 = requests.post(
                TELEGRAM_SEND_URL.format(token=bot_token),
                json=payload,
                timeout=timeout,
            )
            if resp2.status_code == 200 and (resp2.json().get("ok") is True):
                return True
        print(f"[TELEGRAM ERROR] HTTP {resp.status_code}: {resp.text[:250]}")
        return False
    except Exception as e:
        print(f"[TELEGRAM ERROR] Exception: {e}")
        return False
