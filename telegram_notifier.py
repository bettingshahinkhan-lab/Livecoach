"""
Telegram Bot Alert, Full-Time Settlement & Multi-Light Win-Rate Notifier (v4 — HTML)
- Crisp entry light badges (Titanium Dual, Titanium, Dual Green, Super Gold, Gold, Entry)
- Shows exact 7G date range on every HT card (visual proof of zero stale CSV!)
- On Full Time (FT), reports WIN/LOSS + exact Entry Light + Full Win-Rate table across ALL lights!
"""

import html
from typing import Dict, Tuple
import requests

from engine_v46 import AnalysisOutput

TELEGRAM_SEND_URL = "https://api.telegram.org/bot{token}/sendMessage"

TIER_LABELS_FA = {
    1: "غول (~1.4)",
    2: "قوی (~1.8)",
    3: "متوسط (~2.5)",
    4: "ضعیف (3.5+)",
}

LIGHT_BADGES_FA = {
    "TITANIUM_DUAL": "💎 تیتانیوم دوبل (TITANIUM DUAL)",
    "TITANIUM":      "💎 تیتانیوم (TITANIUM)",
    "DUAL_GREEN":    "🟢 چراغ سبز دوموتوره (DUAL GREEN)",
    "SUPER_GOLD":    "🌟 سوپرگلد (SUPER GOLD)",
    "GOLD":          "🟡 گلد (GOLD)",
    "ENTRY":         "⚪ ورود (ENTRY)",
    "RED_SHIELD":    "⛔ سپر قرمز (NO BET)",
    "STANDBY":       "⏸ خنثی (STANDBY)",
}

TAB_TIER_FA = {
    "TITANIUM":   "💎 TITANIUM",
    "SUPER_GOLD": "🌟 SUPER GOLD",
    "GOLD":       "🟡 GOLD",
    "ENTRY":      "⚪ ENTRY",
    "NO_BET":     "⛔ NO BET",
    "STANDBY":    "⏸ خنثی",
}


def light_badge(grade: str) -> str:
    return LIGHT_BADGES_FA.get(str(grade), str(grade))


def tab_tier_badge(tier: str) -> str:
    return TAB_TIER_FA.get(str(tier), str(tier))


def _fmt_stat(t: Tuple[int, int, float]) -> str:
    w, n, pct = t
    return f"{w}/{n} ({pct:.1f}%)" if n > 0 else "0/0 (—)"


def format_match_alert_html(
    res: AnalysisOutput,
    league_name_fa: str,
    clock_str: str = "HT",
    odds_source: str = "espn_closing_prematch",
    home_7g_range: str = "",
    away_7g_range: str = "",
    opening_oh: float = 0.0,
    opening_oa: float = 0.0,
    is_demo: bool = False,
) -> str:
    h_name = html.escape(res.home_name)
    a_name = html.escape(res.away_name)
    lg_fa = html.escape(league_name_fa)
    clk = html.escape(clock_str or "HT")
    g1h = res.lh + res.la
    ft_o05 = f"{g1h + 0.5:.1f}"
    ft_o15 = f"{g1h + 1.5:.1f}"
    src_lbl = "ESPN رایگان" if "espn" in odds_source else "Sharp Odds API"
    badge = light_badge(res.signal_grade)

    demo_banner = "🧪 <b>[پیام آزمایشی / DEMO]</b>\n" if is_demo else ""

    lines = [
        f"{demo_banner}🚦 <b>چراغ ورود: {html.escape(badge)}</b>",
        f"🏆 <b>{lg_fa}</b>  |  ⏱ <code>{clk}</code>",
        f"⚽ <b>{h_name}  {res.lh} - {res.la}  {a_name}</b>",
        f"📊 ضریب بسته شدن پیش‌بازی ({src_lbl}): <code>{res.oh:.2f} / {res.oa:.2f}</code>  |  تمپو: <code>{res.inv_sum:.2f}</code>",
    ]

    if opening_oh > 1.01 and opening_oa > 1.01 and (abs(opening_oh - res.oh) >= 0.08 or abs(opening_oa - res.oa) >= 0.30):
        lines.append(
            f"📉 حرکت ضریب قبل بازی: <code>{opening_oh:.2f}/{opening_oa:.2f}</code> ➔ <code>{res.oh:.2f}/{res.oa:.2f}</code>"
        )

    if (res.shots_h + res.shots_a) > 0 or (res.corners_h + res.corners_a) > 0:
        lines.append(
            f"🔥 آمار نیمه اول: شوت <code>{res.shots_h}-{res.shots_a}</code> "
            f"(در چارچوب <code>{res.sot_h}-{res.sot_a}</code>)  |  "
            f"کرنر <code>{res.corners_h}-{res.corners_a}</code>"
            + (f"  |  🟥 قرمز <code>{res.red_h}-{res.red_a}</code>" if (res.red_h + res.red_a) > 0 else "")
        )

    lines.append("━━━━━━━━━━━━━━━━━━")
    lines.append(f"🎯 <b>بازار هدف:</b> Over 0.5 نیمه دوم (معادل <b>Over {ft_o05} کل بازی</b>)")
    if res.o15_diamond:
        lines.append(f"💠 <b>الماس O1.5 (26/26):</b> Over 1.5 نیمه دوم (معادل <b>Over {ft_o15} کل بازی</b>)")

    dg_txt = " + ".join(res.dg_rules[:4]) if res.dg_rules else ""
    grt_txt = " + ".join(res.grt_rules[:4]) if res.grt_rules else ""
    g_txt = " + ".join(res.g_reasons) if res.g_reasons else "—"
    t_txt = " + ".join(res.red_shields) if res.red_shields else "پاک ✅"

    sh_line = f"• تب نیمه دوم (5G): <b>{tab_tier_badge(res.sh_tier)}</b>" + (f" (<code>{dg_txt}</code>)" if dg_txt else "")
    gr_line = f"• تب گل تجربی ({res.window_games}G): <b>{tab_tier_badge(res.gr_tier)}</b>" + (f" (<code>{grt_txt}</code>)" if grt_txt else "")
    lines.append(sh_line)
    lines.append(gr_line)
    lines.append(f"• دلایل 7G ({len(res.g_reasons)}/8): <code>{g_txt}</code>  |  سپر قرمز: <code>{t_txt}</code>")

    ht_lbl = TIER_LABELS_FA.get(res.home_power_tier, "خودکار")
    at_lbl = TIER_LABELS_FA.get(res.away_power_tier, "خودکار")
    lines.append(
        f"🧬 ریتم {res.window_games * 2} بازی کلی: O2.5=<code>{res.c7_o25}</code> | O3.5=<code>{res.c7_o35}</code> | "
        f"۲H بی‌گل=<code>{res.c7_z00}</code> | خونسردی=<code>{res.fav_composure_pct:.0f}%</code>"
    )
    if home_7g_range or away_7g_range:
        lines.append(
            f"📅 تاریخچه ۷ بازی کلی: میزبان <code>{html.escape(home_7g_range)}</code> | مهمان <code>{html.escape(away_7g_range)}</code>"
        )
    lines.append(f"⚖️ کلاس قدرت: {ht_lbl} 🆚 {at_lbl}")

    lines.append("━━━━━━━━━━━━━━━━━━")
    lines.append(
        f"💰 <b>دروازه قیمت (+EV):</b> حداقل ضریب <b>{res.min_ev_odds_o05:.2f}+</b> "
        f"(منصفانه <code>{res.fair_odds_o05:.2f}</code> • احتمال <code>{res.realistic_prob_pct:.1f}%</code>)"
    )
    lines.append(f"🛡 <b>حجم پیشنهادی:</b> {html.escape(res.recommended_stake_pct)}")
    lines.append("📡 <i>پیگیری خودکار تا پایان بازی (FT) و ثبت در وین‌ریت و CSV فعال است.</i>")
    return "\n".join(lines)


def format_ft_settlement_html(
    settled_rec: Dict,
    stats: Dict[str, Tuple[int, int, float]],
    is_demo: bool = False,
) -> str:
    h_name = html.escape(str(settled_rec.get("home_name", "")))
    a_name = html.escape(str(settled_rec.get("away_name", "")))
    lg_fa = html.escape(str(settled_rec.get("league_name_fa", settled_rec.get("league_code", ""))))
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

    demo_banner = "🧪 <b>[تسویه آزمایشی / DEMO FT]</b>\n" if is_demo else ""
    res_badge = "✅ <b>برد شد! (WIN)</b>" if won else "❌ <b>باخت شد (LOSS)</b>"

    dg_tag = f" [{'+'.join(dg_rules[:3])}]" if dg_rules else ""
    grt_tag = f" [{'+'.join(grt_rules[:3])}]" if grt_rules else (f" [{'+'.join(g_reasons[:3])}]" if g_reasons else "")

    lines = [
        f"{demo_banner}🏁 <b>نتیجه نهایی (FT)</b> — {res_badge}",
        f"🏆 <b>{lg_fa}</b>",
        f"⚽ <b>{h_name}  {fth} - {fta}  {a_name}</b>",
        f"📌 نیمه اول: <code>{lh}-{la}</code> ➔ نهایی: <code>{fth}-{fta}</code>  |  گل نیمه دوم: <b>+{g2h}</b>",
        f"📊 ضریب پیش‌بازی: <code>{float(settled_rec.get('oh', 0)):.2f} / {float(settled_rec.get('oa', 0)):.2f}</code>",
        "━━━━━━━━━━━━━━━━━━",
        f"🚦 <b>چراغ ورود:</b> {html.escape(light_badge(grade))}",
        f"   ├ تب نیمه دوم (5G): <code>{sh_tier}{dg_tag}</code>",
        f"   └ تب گل تجربی (7G): <code>{gr_tier}{grt_tag}</code>",
    ]
    if settled_rec.get("o15_diamond"):
        o15_b = "✅ برد" if settled_rec.get("o15_win") else "❌ باخت"
        lines.append(f"💠 نتیجه الماس Over 1.5: <b>{o15_b}</b>")

    lines.extend([
        "━━━━━━━━━━━━━━━━━━",
        "📊 <b>وین‌ریت لایو کل چراغ‌های Over گل تا الان:</b>",
        f"🎯 <b>کل تاییدیه‌های Over گل:</b> <b>{_fmt_stat(stats['all_over_confirmed'])}</b>",
        f"• 💎 تیتانیوم (DG / GRT): <b>{_fmt_stat(stats['titanium_any'])}</b>",
        f"• 🟢 چراغ سبز دوموتوره: <code>{_fmt_stat(stats['light_dual_green'])}</code>",
        f"• 🌟 سوپرگلد (Super Gold): <code>{_fmt_stat(stats['light_super_gold'])}</code>",
        f"• 🟡 گلد (Gold): <code>{_fmt_stat(stats['light_gold'])}</code>",
        f"• ⚪ ورود (Entry): <code>{_fmt_stat(stats['light_entry'])}</code>",
        "━━━━━━━━━━━━━━━━━━",
        f"📈 تب نیمه دوم کل: <code>{_fmt_stat(stats['sh_confirmed'])}</code>  |  🔥 تب ۷G کل: <code>{_fmt_stat(stats['gr_confirmed'])}</code>",
        f"⛔ سپر قرمز (تست تله): <code>{_fmt_stat(stats['red_shields'])}</code>  |  🗂 آرشیو CSV: <b>{stats['total_collected'][1]}</b> بازی",
    ])
    return "\n".join(lines)


def format_stats_report_html(
    stats: Dict[str, Tuple[int, int, float]],
    teams_count: int,
    pending_count: int,
) -> str:
    lines = [
        "📊 <b>کارنامه کامل وین‌ریت لایو — HEAD COACH v46.2 Pro</b>",
        f"📚 بانک تیم‌ها (7G کلی): <b>{teams_count}</b> تیم  |  ⏳ در جریان تا FT: <b>{pending_count}</b>",
        f"🗂 کل بازی‌های ثبت‌شده در CSV: <b>{stats['total_collected'][1]}</b> (پایه گل ۲H: <code>{_fmt_stat(stats['total_collected'])}</code>)",
        "━━━━━━━━━━━━━━━━━━",
        f"🎯 <b>مجموع کل تاییدیه‌های Over گل:</b> <b>{_fmt_stat(stats['all_over_confirmed'])}</b>",
        f"   • 💎 تیتانیوم دوبل (DG+GRT): <code>{_fmt_stat(stats['light_titanium_dual'])}</code>",
        f"   • 💎 کل تیتانیوم (DG یا GRT): <b>{_fmt_stat(stats['titanium_any'])}</b>",
        f"   • 🟢 چراغ سبز دوموتوره: <code>{_fmt_stat(stats['light_dual_green'])}</code>",
        f"   • 🌟 سوپرگلد (Super Gold): <code>{_fmt_stat(stats['light_super_gold'])}</code>",
        f"   • 🟡 گلد (Gold): <code>{_fmt_stat(stats['light_gold'])}</code>",
        f"   • ⚪ ورود (Entry): <code>{_fmt_stat(stats['light_entry'])}</code>",
        "━━━━━━━━━━━━━━━━━━",
        f"📈 <b>تفکیک تب نیمه دوم (5G):</b> <b>{_fmt_stat(stats['sh_confirmed'])}</b>",
        f"   ├ 💎 Titanium (DG00-15): <code>{_fmt_stat(stats['sh_titanium'])}</code>",
        f"   ├ 🌟 Super Gold (ovSG): <code>{_fmt_stat(stats['sh_super_gold'])}</code>",
        f"   ├ 🟡 Gold (ovGold): <code>{_fmt_stat(stats['sh_gold'])}</code>",
        f"   ├ ⚪ Entry (ovEntry): <code>{_fmt_stat(stats['sh_entry'])}</code>",
        f"   └ 💠 O1.5 Diamond (26/26): <code>{_fmt_stat(stats['o15_diamond'])}</code>",
        "━━━━━━━━━━━━━━━━━━",
        f"🔥 <b>تفکیک تب گل تجربی (7G):</b> <b>{_fmt_stat(stats['gr_confirmed'])}</b>",
        f"   ├ 💎 Titanium (GRT01-09): <code>{_fmt_stat(stats['gr_titanium'])}</code>",
        f"   ├ 🌟 Super Gold (3+ G): <code>{_fmt_stat(stats['gr_super_gold'])}</code>",
        f"   ├ 🟡 Gold (2 G): <code>{_fmt_stat(stats['gr_gold'])}</code>",
        f"   └ ⚪ Entry (1 G): <code>{_fmt_stat(stats['gr_entry'])}</code>",
        "━━━━━━━━━━━━━━━━━━",
        f"⛔ <b>سپرهای قرمز (T1-T5 • عدم ورود):</b> <code>{_fmt_stat(stats['red_shields'])}</code>",
    ]
    return "\n".join(lines)


def send_telegram_message(
    bot_token: str,
    chat_id: str,
    text_html: str,
    timeout: int = 12,
) -> bool:
    if not bot_token or not chat_id:
        print("[TELEGRAM] Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID — printing locally:")
        print(text_html)
        return False
    try:
        resp = requests.post(
            TELEGRAM_SEND_URL.format(token=bot_token),
            json={
                "chat_id": chat_id,
                "text": text_html,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=timeout,
        )
        if resp.status_code == 200 and (resp.json().get("ok") is True):
            return True
        print(f"[TELEGRAM ERROR] HTTP {resp.status_code}: {resp.text[:250]}")
        return False
    except Exception as e:
        print(f"[TELEGRAM ERROR] Exception: {e}")
        return False
