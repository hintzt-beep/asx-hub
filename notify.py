"""Notifier agent: phone alerts through ntfy. One alert per recommendation waiting for approval, one short daily summary.

No AI. Never sends an alert for a draft the risk check vetoed. A failed push never breaks a run.
Env: NTFY_TOPIC_TY (the topic). The "Open Iron Paw" button opens the Android app (ironpaw://open); IRONPAW_URL can override it.
"""
import os
import urllib.request
from datetime import datetime

from data import SYD, code

COMMSEC_URL = "https://www.commsec.com.au/"
APP_LINK = "ironpaw://open"   # answered only by the Iron Paw Android app


def push(title, body, tags="bell", priority="default", actions=True):
    topic = os.environ.get("NTFY_TOPIC_TY", "")
    if not topic:
        print("No ntfy topic set, not sent:", title)
        return False
    headers = {"Title": title, "Tags": tags, "Priority": priority}
    if actions:  # ironpaw://open opens the Iron Paw Android app; IRONPAW_URL (optional) overrides it with a web link
        headers["Actions"] = f"view, Open Iron Paw, {os.environ.get('IRONPAW_URL') or APP_LINK}; view, Open CommSec, {COMMSEC_URL}"
    try:
        req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=body.encode("utf-8"), headers=headers)
        urllib.request.urlopen(req, timeout=15)
        return True
    except Exception as e:
        print("Notify failed:", title, e)
        return False


def when(iso):
    return datetime.fromisoformat(iso).astimezone(SYD).strftime("%a %d %b, %-I:%M%p").replace("AM", "am").replace("PM", "pm")


def buy_text(r, acct_value):
    c = code(r["ticker"])
    lines = [f"Paper signal, waiting for your approval",
             f"Prices delayed about 20 min · valid until {when(r['valid_until'])}",
             "",
             f"Entry ${r['entry']:,.2f} · Stop ${r['stop']:,.2f}" + (f" · Target ${r['target']:,.2f}" if r.get("target") else ""),
             f"Risk/reward 1 : {r['rr']:.1f}" if r.get("rr") else
             (f"No fixed target: it rides the trend until the stop, which rises to {r['trail'] * 100:g}% below the highest price" if r.get("trail")
              else "No fixed target: the rule holds until the stop") + (f" or {r['hold_days']} days" if r.get("hold_days") else ""),
             "",
             f"Buy {r['shares']} shares · about ${r['cost']:,.0f}",
             f"Max loss if stopped: ${r['max_loss']:,.2f} incl. CommSec fees ${r['fee_in']:g} in + ${r['fee_out']:g} out "
             f"({r['max_loss'] / acct_value * 100:.1f}% of account)",
             f"Why: {r['reason']}",
             *([f"Rank: {r['rank']} today ({r['strength_3m_pct']:+.1f}% over 3 months)"] if r.get("rank") else []),
             f"Evidence: {r.get('evidence', 'weak')}" + (" (practice only, could be luck)" if r.get("evidence") == "unproven" else ""),
             "",
             "To place it for real:",
             f"1. Open CommSec and search {c}",
             f"2. Buy {r['shares']} shares, limit price ${r['limit']:,.2f}",
             "3. Review, then submit",
             f"4. Add a stop-loss conditional order at ${r['stop']:,.2f} and check it's accepted"]
    if r.get("trail"):
        up = 1 / (1 - r["trail"]) * (1 - (r["entry"] - r["stop"]) / r["entry"]) - 1  # rise at which the trailing level passes the stop
        lines[-1] = (f"4. Add a stop-loss conditional order at ${r['stop']:,.2f} and check it's accepted. If the price climbs about "
                     f"{up * 100:.0f}% above your buy, swap it for a {r['trail'] * 100:g}% trailing stop")
    return f"IRON PAW - BUY - {c}", "\n".join(lines)


def sell_text(r):
    c = code(r["ticker"])
    body = "\n".join([f"Paper signal, waiting for your approval",
                      f"Prices delayed about 20 min · valid until {when(r['valid_until'])}",
                      "",
                      f"Sell {r['shares']} shares at about ${r['entry']:,.2f}",
                      f"Estimated result after fees: {'+' if r['est_pnl'] >= 0 else '-'}${abs(r['est_pnl']):,.2f}",
                      f"Why: {r['reason']}",
                      "",
                      "To place it for real:",
                      f"1. Open CommSec and cancel the stop-loss order on {c}",
                      f"2. Sell {r['shares']} shares (limit about ${r['entry']:,.2f})",
                      "3. Review, then submit"])
    return f"IRON PAW - SELL - {c}", body


def recommendation(r, acct_value):
    title, body = buy_text(r, acct_value) if r["side"] == "BUY" else sell_text(r)
    return push(title, body, "chart_with_upwards_trend" if r["side"] == "BUY" else "chart_with_downwards_trend", "high")


def sold(t):
    c = code(t["ticker"])
    kind = "trailing stop" if "Trailing" in t["reason"] else "stop loss"
    body = "\n".join([f"Your {kind} sold {t['shares']} shares at ${t['price']:,.2f} (paper account).",
                       f"Result after fees: {'+' if t['pnl'] >= 0 else '-'}${abs(t['pnl']):,.2f}",
                       "",
                       "If you traded this for real:",
                       f"1. Open CommSec and check your stop order on {c} has filled",
                       "2. Check the position is closed and nothing is left over"])
    return push(f"IRON PAW - SOLD - {c}", body, "money_with_wings" if t["pnl"] >= 0 else "red_circle", "high")


def lock_profit(pos):
    c = code(pos["ticker"])
    mark = pos.get("mark", pos["entry"])
    up = (mark / pos["entry"] - 1) * 100
    body = "\n".join([f"{c} is up {up:.0f}% since you bought at ${pos['entry']:,.2f} (now about ${mark:,.2f}).",
                       f"The trailing stop has taken over: it's now ${pos['stop']:,.2f} and rises as the price climbs, locking in profit.",
                       "",
                       "If you traded this for real:",
                       f"1. Open CommSec and cancel your stop-loss order on {c}",
                       f"2. Add a {pos['trail'] * 100:g}% trailing stop conditional order (or a stop at ${pos['stop']:,.2f}) and check it's accepted"])
    return push(f"IRON PAW - LOCK IN PROFIT - {c}", body, "lock", "high")


def summary(value, vas_pct, my_pct, waiting, trades_today, stopped_today):
    lines = [f"Account ${value:,.2f} ({my_pct:+.2f}%)" + (f" vs VAS {vas_pct:+.2f}%" if vas_pct is not None else "")]
    for t in trades_today:
        lines.append(f"{t['side'].title()} {code(t['ticker'])} {t['shares']} @ ${t['price']:,.2f}" +
                     (f" ({'+' if t['pnl'] >= 0 else '-'}${abs(t['pnl']):,.2f})" if "pnl" in t else ""))
    if stopped_today:
        lines.append(f"{stopped_today} stop-loss sale{'s' if stopped_today != 1 else ''} today")
    lines.append(f"{waiting} signal{'s' if waiting != 1 else ''} waiting for you" if waiting else "Nothing waiting for you")
    return push("IRON PAW - daily summary", "\n".join(lines), "bar_chart", "default", actions=False)
