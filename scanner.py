"""Scanner agent: once each trading evening, applies the active Strategy Lab rule to the ASX list and drafts
trade recommendations (BUY), plus SELL recommendations for take-profit and time exits.

No AI. It uses the Strategy Lab's own indicator and signal code, so the live rule is exactly the rule the lab
tested. Drafts go to the risk agent before anyone sees them. Nothing is ever bought or sold here.
"""
from datetime import datetime

import pandas as pd

import account
import risk
import strategy_lab as lab
from data import BENCH, NAMES, SYD, UNIVERSE, code, next_trading_close

# The rule in use until you approve another. Switched on 8 Dec 2026 for practice: the best of the 2 survivors from the
# corrected ASX 200 lab run (Jun 2015 to Dec 2026). It beat VAS in practice and on unseen data, but did NOT pass the
# sturdiness test, and 2 survivors is about what luck alone gives. Paper money only, labelled unproven on every signal.
# Set "paused": True to stop new buy signals (exits and stops keep running).
DEFAULT_RULE = {
    "id": "trend-dip20-stop5-trail20", "family": "trend", "params": {"fast": 20, "slow": 50, "pull": True}, "regime": "",
    "exit": {"stop": 0.05, "target": None, "trail": 0.20, "hold": None},
    "evidence": "unproven", "lab_run": "2026-12-08",
    "lab_numbers": {"practice_return_pct": 235.9, "practice_trades": 87, "test_return_pct": 84.12, "test_trades": 36, "test_worst_drop_pct": 11.1,
                    "vas_practice_pct": 76.81, "vas_test_pct": 39.42},
}
EVIDENCE = {"strong": "Strong: far more survivors than luck explains.",
            "unproven": "Unproven, practice only: it beat VAS in the lab, but failed the sturdiness test and could be luck.",
            "weak": "Weak: the lab found about as many survivors as luck alone would give.",
            "none": "None: nothing beat Buy and Hold on unseen data."}


def plain(rule):
    return lab.describe(rule["family"], rule["params"], rule["regime"], rule["exit"])


def finished_bars(df, now):
    """Daily bars up to the last finished session (today's bar only once the market has closed)."""
    if df is None or not len(df):
        return None
    last = pd.Timestamp(df.index[-1]).date()
    s = now.astimezone(SYD)
    if last == s.date() and s.time() < datetime.strptime("16:15", "%H:%M").time():
        return df.iloc[:-1]
    return df


def why(rule, f, i, ticker):
    """One plain-English reason built from the numbers that triggered the rule."""
    fam, p = rule["family"], rule["params"]
    c = f["c"][i]
    if fam == "oversold":
        r = f"RSI is {f['rsi'][i]:.0f} (under {p['rsi']} means it has been sold hard)"
        if p.get("tick"):
            r += " and it closed higher than the day before"
    elif fam == "breakout":
        r = f"Closed at ${c:,.2f}, above its {p['n']}-day high of ${f['hi' + str(p['n'])][i]:,.2f}"
        if p.get("vol"):
            r += f", on {f['volr'][i]:.1f}x normal volume"
    elif fam == "dip":
        r = f"Down {abs(f['ret10'][i]) * 100:.1f}% in 10 days"
    elif fam == "cross":
        r = "The 20-day average just crossed above the 50-day (a golden cross)"
    else:
        r = (f"In an uptrend (above its {p['fast']}-day average, which is above its {p['slow']}-day and rising)"
             + (f" and it has dipped back to near the {p['fast']}-day (${f['sma' + str(p['fast'])][i]:,.2f})" if p.get("pull") else ""))
    return f"{r}. Rule: {plain(rule)}"


def draft_buy(rule, ticker, df, f, i, a, s, now):
    entry = float(f["c"][i])
    ex = rule["exit"]
    stop = round(entry * (1 - ex["stop"]), 3)
    target = round(entry * (1 + ex["target"]), 3) if ex.get("target") else None
    shares = risk.size(entry, stop, account.value(a), a["cash"], s)
    bar = str(pd.Timestamp(df.index[i]).date())
    rec = {"id": f"{bar}-{code(ticker)}-BUY", "side": "BUY", "ticker": ticker, "name": NAMES.get(ticker, code(ticker)),
           "entry": round(entry, 3), "limit": round(entry * (1 + s["limit_slack_pct"] / 100), 3), "stop": stop, "target": target,
           "trail": ex.get("trail"), "hold_days": ex.get("hold"), "shares": shares, "bar": bar,
           "created": now.isoformat(), "valid_until": next_trading_close(now).isoformat(),
           "reason": why(rule, f, i, ticker), "rule_id": rule["id"], "evidence": rule.get("evidence", "weak"), "status": "pending"}
    rec.update(risk.plan(entry, stop, target, max(shares, 1)))
    rec["risk_pct_of_account"] = round(rec["max_loss"] / account.value(a) * 100, 2)
    return rec


def draft_sell(pos, px, reason, now, bar):
    proceeds = pos["shares"] * px * (1 - account.SLIP)
    pnl = proceeds - account.sell_fee(proceeds) - pos["shares"] * pos["entry"] - pos["fees"]
    return {"id": f"{bar}-{code(pos['ticker'])}-SELL", "side": "SELL", "ticker": pos["ticker"], "name": NAMES.get(pos["ticker"], code(pos["ticker"])),
            "entry": round(px, 3), "shares": pos["shares"], "est_pnl": round(pnl, 2), "bar": bar, "created": now.isoformat(),
            "valid_until": next_trading_close(now).isoformat(), "reason": reason, "status": "pending"}


def scan(mkt, a, rule, s, pending, now, recent=()):
    """Returns (new recommendations that passed the risk check, vetoed drafts with their reasons).
    recent: tickers already recommended in the last week (approved, rejected or expired), so you aren't asked twice."""
    regimes = {}
    bench = finished_bars(mkt.daily(BENCH), now)
    if rule.get("regime") == "own" and bench is not None:
        regimes["own"] = bench["Close"] > bench["Close"].rolling(200).mean()
    out, vetoed = [], []
    waiting = {r["ticker"] for r in pending if r["side"] == "BUY"}
    selling = {r["ticker"] for r in pending if r["side"] == "SELL"}

    # Exits that need your approval: take-profit and time limits (stops are your CommSec stop orders)
    for pos in list(a["positions"]):
        if pos["ticker"] in selling:
            continue
        df = finished_bars(mkt.daily(pos["ticker"]), now)
        if df is None or not len(df):
            continue
        last, bar = df.iloc[-1], str(pd.Timestamp(df.index[-1]).date())
        reason = None
        if pos.get("target") and float(last["High"]) >= pos["target"]:
            reason = f"Reached the profit target of ${pos['target']:,.2f}. Selling takes the planned profit."
        elif pos.get("hold_days"):
            days = int((df.index > pd.Timestamp(datetime.fromisoformat(pos["opened"]).astimezone(SYD).date())).sum())
            if days >= pos["hold_days"]:
                reason = f"Held {days} trading days, the rule's limit is {pos['hold_days']}. Time to sell."
        if reason:
            out.append(draft_sell(pos, float(last["Close"]), reason, now, bar))

    # New buys (none while the rule is paused; exits above still run)
    found = []
    for t in ([] if rule.get("paused") else UNIVERSE):
        if t in recent:
            continue
        df = finished_bars(mkt.daily(t), now)
        if df is None or len(df) < 260:
            continue
        f = lab.features(df, regimes)
        sig = lab.signal(f, rule["family"], rule["params"], rule.get("regime", ""))
        i = len(df) - 1
        if not sig[i]:
            continue
        rec = draft_buy(rule, t, df, f, i, a, s, now)
        rec["strength_3m_pct"] = round(lab.rank_score(df["Close"].values, i) * 100, 1)
        found.append(rec)

    # Best first: when there are more signals than free slots, the slots go to the strongest 3-month risers
    found.sort(key=lambda r: -r["strength_3m_pct"])
    for n, rec in enumerate(found, 1):
        rec["rank"] = f"{n} of {len(found)}"
        ok, no = risk.check(rec, a, s, waiting, now)
        if ok:
            out.append(rec)
            waiting.add(rec["ticker"])
        else:
            rec.update(status="vetoed", veto=no)
            vetoed.append(rec)
    return out, vetoed
