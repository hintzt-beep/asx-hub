"""The paper account: A$10,000 of pretend money, CommSec fees, 0.1% slippage, and a Buy and Hold VAS benchmark.

No AI, no real orders. Stored in Supabase as system/paper_account. Every fill goes through here.
"""
import math
from datetime import datetime, timedelta

import pandas as pd

from data import BENCH, SYD

START_CASH = 10000.0
SLIP = 0.001                    # 0.1% against us on every fill
MAX_TRADE = 10000.0             # the CommSec tiers we were given stop at $10,000
HISTORY_EVERY = timedelta(minutes=30)
DOC = "ironpaw_account"   # its own name: an older "paper_account" from the first paper bot is left as it was


def commsec(amount):
    """CommSec online: $5 up to $1,000, $10 up to $3,000, $19.95 up to $10,000. None above that (never invented)."""
    if amount <= 1000:
        return 5.0
    if amount <= 3000:
        return 10.0
    if amount <= MAX_TRADE:
        return 19.95
    return None


def sell_fee(amount):
    f = commsec(amount)
    return f if f is not None else commsec(MAX_TRADE)  # above the tiers: use the top tier we were given


def new_account(now, vas_px=None):
    a = {"start": now.isoformat(), "start_cash": START_CASH, "cash": START_CASH, "positions": [], "trades": [],
         "fees_paid": 0.0, "peak": START_CASH, "history": [], "bench": None, "last_scan_day": "", "last_summary_day": ""}
    set_bench(a, vas_px, now)
    return a


def set_bench(a, vas_px, now):
    """Buy and Hold VAS with the same $10,000 on day one, fees included. Never sells."""
    if a.get("bench") or not vas_px:
        return
    fill = vas_px * (1 + SLIP)
    units = math.floor((START_CASH - commsec(START_CASH)) / fill)
    a["bench"] = {"units": units, "cash": START_CASH - units * fill - commsec(units * fill), "price": fill, "time": now.isoformat()}


def bench_value(a, vas_px):
    b = a.get("bench")
    if not b or not vas_px:
        return None
    return b["cash"] + b["units"] * vas_px


def value(a):
    return a["cash"] + sum(p["shares"] * p.get("mark", p["entry"]) for p in a["positions"])


def pct(v, base=START_CASH):
    return (v / base - 1) * 100


def held(a, ticker):
    return next((p for p in a["positions"] if p["ticker"] == ticker), None)


def buy(a, rec, px, now):
    """Fill an approved BUY at `px` (0.1% slippage added). Returns the trade, or None with a reason if it no longer fits."""
    fill = px * (1 + SLIP)
    shares = rec["shares"]
    cost = shares * fill
    f = commsec(cost)
    if f is None or cost + f > a["cash"] + 1e-9:
        return None, "not enough cash"
    a["cash"] -= cost + f
    a["fees_paid"] += f
    a["positions"].append({"ticker": rec["ticker"], "shares": shares, "entry": fill, "entry_px": px, "fees": f,
                           "stop": rec["stop"], "stop0": rec["stop"], "target": rec.get("target"), "trail": rec.get("trail"), "hold_days": rec.get("hold_days"),
                           "high": px, "mark": px, "opened": now.isoformat(), "checked": now.isoformat(), "rec_id": rec["id"],
                           "reason": rec["reason"], "rule": rec.get("rule_id")})
    t = {"time": now.isoformat(), "side": "BUY", "ticker": rec["ticker"], "price": fill, "shares": shares, "fee": f,
         "reason": rec["reason"], "rec_id": rec["id"]}
    a["trades"].append(t)
    return t, ""


def sell(a, pos, px, reason, now, how):
    """Close a position at `px` (0.1% slippage taken off). P/L is after both fees and slippage. how: 'stop' or 'approved'."""
    fill = px * (1 - SLIP)
    proceeds = pos["shares"] * fill
    f = sell_fee(proceeds)
    pnl = proceeds - f - pos["shares"] * pos["entry"] - pos["fees"]
    a["cash"] += proceeds - f
    a["fees_paid"] += f
    a["positions"].remove(pos)
    t = {"time": now.isoformat(), "side": "SELL", "ticker": pos["ticker"], "price": fill, "shares": pos["shares"], "fee": f,
         "reason": reason, "pnl": round(pnl, 2), "how": how, "opened": pos["opened"], "rec_id": pos.get("rec_id")}
    a["trades"].append(t)
    return t


def protect(a, pos, df, now):
    """Walk the 5-minute bars since the last check, oldest first: the stop (a conditional order you set in CommSec) fills
    by itself. A trailing stop rises with the high. Returns the SELL trade if the stop was hit."""
    if df is None or not len(df):
        return None
    rows = df[df.index > pd.Timestamp(pos["checked"])]
    for i, (ts, r) in enumerate(rows.iterrows()):
        if float(r["Low"]) <= pos["stop"]:
            px = min(pos["stop"], float(r["Open"]))  # a gap down fills at the open, which is worse
            kind = "Trailing stop" if pos.get("trail") else "Stop loss"
            return sell(a, pos, px, f"{kind} hit at ${px:,.2f}: your stop-loss order sold it to cap the loss.", now, "stop")
        pos["high"] = max(pos["high"], float(r["High"]))
        if pos.get("trail"):
            pos["stop"] = max(pos["stop"], pos["high"] * (1 - pos["trail"]))
            if pos["stop"] > pos.get("stop0", pos["stop"]) + 1e-9:
                pos["trail_on"] = True  # the trailing stop has taken over: time to lock in profit
        if i < len(rows) - 1:
            pos["checked"] = ts.isoformat()  # the newest bar is still forming, so look at it again next run
    return None


def snapshot(a, now, vas_px):
    """Account and benchmark value every 30 minutes, for the chart and the worst-drop figure."""
    v = value(a)
    a["peak"] = max(a.get("peak", START_CASH), v)
    h = a["history"]
    if not h or now - datetime.fromisoformat(h[-1]["t"]) >= HISTORY_EVERY:
        h.append({"t": now.isoformat(), "v": round(v, 2), "b": round(bench_value(a, vas_px), 2) if bench_value(a, vas_px) else None})
        del h[:-3000]


def day_change(a, now):
    """How much the account has moved today (Sydney): value now minus the last snapshot before today."""
    d = now.astimezone(SYD).date()
    before = [h["v"] for h in a["history"] if datetime.fromisoformat(h["t"]).astimezone(SYD).date() < d]
    return value(a) - (before[-1] if before else a.get("start_cash", START_CASH))


def stats(a):
    sells = [t for t in a["trades"] if t["side"] == "SELL"]
    wins = sum(1 for t in sells if t.get("pnl", 0) > 0)
    worst = 0.0
    peak = None
    for h in a["history"]:
        peak = h["v"] if peak is None else max(peak, h["v"])
        worst = min(worst, (h["v"] / peak - 1) * 100)
    return {"closed": len(sells), "wins": wins, "win_rate": round(wins / len(sells) * 100, 1) if sells else None,
            "realised": round(sum(t.get("pnl", 0.0) for t in sells), 2), "fees": round(a["fees_paid"], 2), "worst_drop_pct": round(worst, 2)}
