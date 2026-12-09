"""Risk agent: sizes each draft trade and vetoes any that break your limits. It never creates trades.

Plain rules, no AI, so every decision is the same every time and easy to check. Settings live in Supabase
(system/settings) and fall back to DEFAULTS.
"""
import math

import account
from data import SECTORS

DEFAULTS = {
    "risk_per_trade_pct": 1.0,     # a stop-out loses about this % of the account, fees included
    "max_position_pct": 25.0,      # most of the account in one share
    "max_open": 6,                 # most positions at once (raised from 4 on 9 Dec at Ty's request)
    "max_sector_pct": 50.0,        # most of the account in one sector
    "daily_loss_limit_pct": 3.0,   # no new buys after the account falls this much in a day
    "loss_brake_pct": 15.0,        # no new buys while the account is this far below its peak
    "max_fee_pct": 2.0,            # never trade if fees are more than this % of the trade
    "limit_slack_pct": 2.0,        # an approved buy fills only up to this much above the entry price
}


def settings(saved=None):
    s = dict(DEFAULTS)
    for k, v in (saved or {}).items():
        if k in DEFAULTS and isinstance(v, (int, float)) and v >= 0:
            s[k] = v
    return s


def size(entry, stop, acct_value, cash, s):
    """Whole shares so a stop-out (both fees and slippage included) loses about risk_per_trade_pct of the account,
    capped by max_position_pct, the cash left and the $10,000 CommSec tier. Returns 0 if not even one share fits."""
    if not (entry and stop and 0 < stop < entry):
        return 0
    fill_in, fill_out = entry * (1 + account.SLIP), stop * (1 - account.SLIP)
    budget = min(s["max_position_pct"] / 100 * acct_value, account.MAX_TRADE)
    budget = min(budget, cash - (account.commsec(min(cash, account.MAX_TRADE)) or 19.95))
    risk_cash = s["risk_per_trade_pct"] / 100 * acct_value
    shares = 0
    for _ in range(3):  # the fee depends on the size, so settle it in a couple of passes
        fees = 2 * (account.commsec(max(shares, 1) * fill_in) or 19.95)
        shares = math.floor(max(risk_cash - fees, 0) / (fill_in - fill_out))
        shares = min(shares, math.floor(max(budget, 0) / fill_in))
    return max(shares, 0)


def plan(entry, stop, target, shares):
    """The numbers shown on every recommendation: cost, fees both ways, max loss and reward after fees, risk/reward."""
    fill_in = entry * (1 + account.SLIP)
    cost = shares * fill_in
    fee_in = account.commsec(cost) or 19.95
    fee_out = account.sell_fee(shares * stop)
    loss = shares * (fill_in - stop * (1 - account.SLIP)) + fee_in + fee_out
    out = {"cost": round(cost, 2), "fee_in": fee_in, "fee_out": fee_out, "max_loss": round(loss, 2)}
    if target:
        gain = shares * (target * (1 - account.SLIP) - fill_in) - fee_in - account.sell_fee(shares * target)
        out["reward"] = round(gain, 2)
        out["rr"] = round(gain / loss, 2) if loss > 0 else None
    return out


def check(rec, a, s, pending_tickers, now):
    """Veto or pass a BUY draft. Returns (ok, reasons). Every reason is one plain sentence."""
    no = []
    v = account.value(a)
    if not (rec.get("stop") and 0 < rec["stop"] < rec["entry"]):
        no.append("It has no valid stop loss below the entry price.")
    if rec["shares"] < 1:
        no.append(f"At {s['risk_per_trade_pct']:g}% risk the account can't buy even one share.")
    cost, fee_in = rec["cost"], rec["fee_in"]
    if rec["shares"] >= 1:
        if fee_in > s["max_fee_pct"] / 100 * cost:
            no.append(f"Fees ${fee_in:,.2f} would be {fee_in / cost * 100:.1f}% of the trade (limit {s['max_fee_pct']:g}%).")
        if cost > s["max_position_pct"] / 100 * v + 0.01:
            no.append(f"It would be {cost / v * 100:.0f}% of the account (limit {s['max_position_pct']:g}%).")
        if cost + fee_in > a["cash"] + 1e-6:
            no.append(f"Not enough cash (${a['cash']:,.2f} free).")
        if rec["max_loss"] > s["risk_per_trade_pct"] / 100 * v * 1.05:
            no.append(f"A stop-out would lose ${rec['max_loss']:,.2f}, over {s['risk_per_trade_pct']:g}% of the account.")
    if account.held(a, rec["ticker"]):
        no.append("You already hold it.")
    if rec["ticker"] in pending_tickers:
        no.append("There's already a signal waiting for it.")
    if len(a["positions"]) + len(pending_tickers) >= s["max_open"]:
        no.append(f"Already {len(a['positions'])} open and {len(pending_tickers)} waiting (limit {s['max_open']:g}).")
    sector = SECTORS.get(rec["ticker"], rec["ticker"])  # a share without a known sector counts as its own
    in_sector = sum(p["shares"] * p.get("mark", p["entry"]) for p in a["positions"] if SECTORS.get(p["ticker"], p["ticker"]) == sector) + cost
    if in_sector > s["max_sector_pct"] / 100 * v:
        no.append(f"{sector} would be {in_sector / v * 100:.0f}% of the account (limit {s['max_sector_pct']:g}%).")
    day = account.day_change(a, now)
    if day < -s["daily_loss_limit_pct"] / 100 * v:
        no.append(f"The account is down ${-day:,.2f} today, past the {s['daily_loss_limit_pct']:g}% daily loss limit.")
    if v < a.get("peak", v) * (1 - s["loss_brake_pct"] / 100):
        no.append(f"The account is more than {s['loss_brake_pct']:g}% below its peak, so the loss brake is on.")
    return (not no), no
