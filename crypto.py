"""Crypto section: a separate paper account for fast crypto trading, with live signals while the app is open.

Paper money only, no exchange connection. Prices from yfinance (AUD pairs). Costs as at CoinSpot Markets: 0.1% fee each way
plus 0.1% slippage. One rule from the Strategy Lab's crypto markets drafts signals on finished bars; you tap Buy and it fills
at once at the latest price. Stops and targets act like orders sitting on the exchange (filled from 5-minute bars, by the
app while it's open and by the 5-minute engine when it isn't). A time limit shows a "Sell now" card. No phone alerts.
Stored in Supabase as system/ironpaw_crypto.
"""
import math
from datetime import datetime, timedelta, timezone

import pandas as pd

import strategy_lab as lab
from data import CRYPTO, CRYPTO_BENCH, SYD

DOC = "ironpaw_crypto"
START_CASH = 5000.0
FEE = 0.001                # CoinSpot Markets
SLIP = 0.001
HISTORY_EVERY = timedelta(minutes=15)
BAR = {"15m": timedelta(minutes=15), "1h": timedelta(hours=1)}

# The rule in use: the best sturdy survivor of the lab's 1-hour crypto market (run of 8 Dec 2026, Dec 2024 to Dec 2026).
# Practice +6.87% (89 trades) while Bitcoin fell 32.9%; unseen test +7.17% (27 trades, worst drop 2.8%) while it fell 35.4%.
# 68 survivors vs ~8.8 by luck; this one beat Bitcoin from 10 of 10 start dates in both periods. A small edge in a falling market.
DEFAULT_RULE = {
    "id": "crypto-dip10-1h-stop5-8h", "interval": "1h", "family": "dip", "params": {"drop": 10, "tick": False}, "regime": "",
    "exit": {"stop": 0.05, "target": None, "trail": None, "hold": 8}, "evidence": "sturdy, small",
    "lab_numbers": {"practice_return_pct": 6.87, "practice_trades": 89, "test_return_pct": 7.17, "test_trades": 27, "test_worst_drop_pct": 2.8,
                    "btc_practice_pct": -32.85, "btc_test_pct": -35.39},
}
EVIDENCE = {"sturdy, small": "Passed every lab test, including sturdiness, but the gains were small (+7% in 7 months) and came "
                             "mostly from avoiding a falling market.", "unproven": "Unproven: practice only."}
SETTINGS = {"risk_per_trade_pct": 1.0, "max_position_pct": 25.0, "max_open": 4, "max_sector_pct": 100.0,
            "daily_loss_limit_pct": 5.0, "loss_brake_pct": 15.0, "max_fee_pct": 2.0, "limit_slack_pct": 1.0}


def price(x):
    return f"${x:,.2f}" if x >= 1 else f"${x:,.4f}"


def code(t):
    return t.replace("-AUD", "")


def plain(rule):
    txt = lab.describe(rule["family"], rule["params"], rule.get("regime", ""), rule["exit"])
    hrs = BAR[rule["interval"]].total_seconds() / 3600
    txt = (txt.replace("the market is above its 200-day average", "Bitcoin is above its 200-bar average").replace("-day", "-bar")
           .replace(" in 10 days", f" over 10 bars ({10 * hrs:g} hours)"))
    hold = rule["exit"].get("hold")
    if hold:
        txt = txt.replace(f"sell after {hold} days", f"sell after {hold} bars ({hold * BAR[rule['interval']].total_seconds() / 3600:g} hours)")
    return f"{txt} On {rule['interval']} bars."


# ---------- Account ----------
def new_account(now, btc_px=None):
    a = {"start": now.isoformat(), "start_cash": START_CASH, "cash": START_CASH, "positions": [], "trades": [], "fees_paid": 0.0,
         "peak": START_CASH, "history": [], "bench": None, "taken": []}
    set_bench(a, btc_px, now)
    return a


def set_bench(a, btc_px, now):
    """Buy and Hold Bitcoin with the same money on day one, fees included."""
    if a.get("bench") or not btc_px:
        return
    fill = btc_px * (1 + SLIP)
    units = START_CASH / (1 + FEE) / fill
    a["bench"] = {"units": units, "price": fill, "time": now.isoformat()}


def value(a):
    return a["cash"] + sum(p["shares"] * p.get("mark", p["entry"]) for p in a["positions"])


def bench_value(a, btc_px):
    b = a.get("bench")
    return b["units"] * btc_px if b and btc_px else None


def held(a, t):
    return next((p for p in a["positions"] if p["ticker"] == t), None)


def size(entry, stop, acct_value, cash):
    """Units so a stop-out (fees and slippage both ways) loses about 1% of the account, capped at 25% and the cash."""
    fill_in, fill_out = entry * (1 + SLIP), stop * (1 - SLIP)
    per_unit = fill_in * (1 + FEE) - fill_out * (1 - FEE)
    if per_unit <= 0:
        return 0.0
    units = SETTINGS["risk_per_trade_pct"] / 100 * acct_value / per_unit
    units = min(units, SETTINGS["max_position_pct"] / 100 * acct_value / fill_in, cash / (1 + FEE) / fill_in)
    return math.floor(max(units, 0) * 1e6) / 1e6


def plan(entry, stop, target, units):
    fill_in = entry * (1 + SLIP)
    cost = units * fill_in
    fee_in = cost * FEE
    out_at = stop * (1 - SLIP)
    fee_out = units * out_at * FEE
    p = {"cost": round(cost, 2), "fee_in": round(fee_in, 2), "fee_out": round(fee_out, 2),
         "max_loss": round(cost + fee_in - units * out_at + fee_out, 2)}
    if target:
        tp = target * (1 - SLIP)
        p["reward"] = round(units * tp * (1 - FEE) - cost - fee_in, 2)
        p["rr"] = round(p["reward"] / p["max_loss"], 2) if p["max_loss"] > 0 else None
    return p


def buy(a, sig, px, now):
    if held(a, sig["ticker"]):
        return None, "You already hold it."
    fill = px * (1 + SLIP)
    units = sig["shares"]
    cost = units * fill
    f = cost * FEE
    if units <= 0 or cost + f > a["cash"] + 1e-6:
        return None, "Not enough cash."
    a["cash"] -= cost + f
    a["fees_paid"] += f
    a["positions"].append({"ticker": sig["ticker"], "shares": units, "entry": fill, "entry_px": px, "fees": f, "stop": sig["stop"],
                           "stop0": sig["stop"], "target": sig.get("target"), "trail": sig.get("trail"), "hold_bars": sig.get("hold_bars"),
                           "bar": sig.get("bar_len", "15m"), "high": px, "mark": px, "opened": now.isoformat(), "checked": now.isoformat(),
                           "rec_id": sig["id"], "reason": sig["reason"], "plan": {k: sig.get(k) for k in ("cost", "max_loss", "rr", "reward")}})
    a["taken"] = (a.get("taken", []) + [sig["id"]])[-200:]
    t = {"time": now.isoformat(), "side": "BUY", "ticker": sig["ticker"], "price": fill, "shares": units, "fee": round(f, 2),
         "reason": sig["reason"], "rec_id": sig["id"]}
    a["trades"].append(t)
    return t, ""


def sell(a, pos, px, reason, now, how):
    fill = px * (1 - SLIP)
    proceeds = pos["shares"] * fill
    f = proceeds * FEE
    pnl = proceeds - f - pos["shares"] * pos["entry"] - pos["fees"]
    a["cash"] += proceeds - f
    a["fees_paid"] += f
    a["positions"].remove(pos)
    t = {"time": now.isoformat(), "side": "SELL", "ticker": pos["ticker"], "price": fill, "shares": pos["shares"], "fee": round(f, 2),
         "reason": reason, "pnl": round(pnl, 2), "how": how, "opened": pos["opened"], "rec_id": pos.get("rec_id")}
    a["trades"].append(t)
    return t


def protect(a, pos, df, now):
    """Walk the 5-minute bars since the last check: stop first (a gap fills at the open), then target, then the trailing stop."""
    if df is None or not len(df):
        return None
    chk = pd.Timestamp(pos["checked"])
    if df.index.tz is None:  # yfinance crypto bars here are plain UTC times
        chk = chk.tz_convert("UTC").tz_localize(None) if chk.tzinfo else chk
    rows = df[df.index > chk]
    for i, (ts, r) in enumerate(rows.iterrows()):
        if float(r["Low"]) <= pos["stop"]:
            px = min(pos["stop"], float(r["Open"]))
            kind = "Trailing stop" if pos["stop"] > pos.get("stop0", pos["stop"]) + 1e-12 else "Stop loss"
            return sell(a, pos, px, f"{kind} hit at {price(px)}.", now, "stop")
        if pos.get("target") and float(r["High"]) >= pos["target"]:
            px = max(pos["target"], float(r["Open"]))
            return sell(a, pos, px, f"Profit target reached at {price(px)}.", now, "target")
        pos["high"] = max(pos["high"], float(r["High"]))
        if pos.get("trail"):
            pos["stop"] = max(pos["stop"], pos["high"] * (1 - pos["trail"]))
        if i < len(rows) - 1:
            pos["checked"] = (ts.tz_localize("UTC") if ts.tzinfo is None else ts).isoformat()
    return None


def snapshot(a, now, btc_px):
    v = value(a)
    a["peak"] = max(a.get("peak", START_CASH), v)
    h = a["history"]
    if not h or now - datetime.fromisoformat(h[-1]["t"]) >= HISTORY_EVERY:
        bv = bench_value(a, btc_px)
        h.append({"t": now.isoformat(), "v": round(v, 2), "b": round(bv, 2) if bv else None})
        del h[:-3000]


def stats(a):
    sells = [t for t in a["trades"] if t["side"] == "SELL"]
    wins = sum(1 for t in sells if t.get("pnl", 0) > 0)
    return {"closed": len(sells), "wins": wins, "win_rate": round(wins / len(sells) * 100) if sells else None,
            "realised": round(sum(t.get("pnl", 0) for t in sells), 2), "fees": round(a["fees_paid"], 2)}


# ---------- Market data ----------
def bars(tickers, interval, period):
    """One download for every coin: {ticker: DataFrame} with a UTC index. Missing coins are left out, never made up."""
    import yfinance as yf
    out = {}
    try:
        raw = yf.download(tickers, period=period, interval=interval, progress=False, auto_adjust=True, group_by="ticker", threads=True)
    except Exception as e:
        print("Crypto price fetch failed:", e)
        return out
    for t in tickers:
        try:
            df = raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw
            df = df[["Open", "High", "Low", "Close", "Volume"]].dropna()
        except Exception:
            continue
        if len(df):
            idx = pd.to_datetime(df.index)
            df.index = idx.tz_convert("UTC").tz_localize(None) if idx.tz is not None else idx
            out[t] = df[df["Close"] > 0]
    return out


def finished(df, interval, now):
    """Drop the bar that is still forming, so signals only use closed bars (as the lab did)."""
    if df is None or not len(df):
        return df
    now_naive = pd.Timestamp(now).tz_convert("UTC").tz_localize(None)
    return df.iloc[:-1] if df.index[-1] + BAR[interval] > now_naive else df


# ---------- Signals ----------
def signals(rule, data, a, now):
    """Live BUY signals from the active rule on finished bars, checked by the same risk limits. Returns (signals, vetoed)."""
    interval = rule["interval"]
    bench = finished(data.get(CRYPTO_BENCH), interval, now)
    regimes = {}
    if bench is not None and len(bench) > 200:
        regimes["own"] = bench["Close"] > bench["Close"].rolling(200).mean()
    out, vetoed = [], []
    v = value(a)
    for t in CRYPTO:
        df = finished(data.get(t), interval, now)
        if df is None or len(df) < 260 or held(a, t):
            continue
        f = lab.features(df, regimes, liq=False)
        sig = lab.signal(f, rule["family"], rule["params"], rule.get("regime", ""))
        i = len(df) - 1
        if not sig[i]:
            continue
        bar_t = pd.Timestamp(df.index[i])
        sid = f"{code(t)}-{bar_t.strftime('%Y%m%d%H%M')}"
        if sid in a.get("taken", []):
            continue
        entry = float(df["Close"].iloc[i])
        ex = rule["exit"]
        stop = entry * (1 - ex["stop"])
        target = entry * (1 + ex["target"]) if ex.get("target") else None
        units = size(entry, stop, v, a["cash"])
        s = {"id": sid, "side": "BUY", "ticker": t, "entry": entry, "limit": entry * (1 + SETTINGS["limit_slack_pct"] / 100),
             "stop": stop, "target": target, "trail": ex.get("trail"), "hold_bars": ex.get("hold"), "bar_len": interval,
             "shares": units, "bar": bar_t.isoformat(), "valid_until": (bar_t + 2 * BAR[interval]).tz_localize("UTC").isoformat(),
             "reason": why(rule, f, i), "evidence": rule.get("evidence", "unproven")}
        s.update(plan(entry, stop, target, max(units, 1e-9)))
        no = check(s, a, now, len(out))
        (out if not no else vetoed).append(s if not no else {**s, "veto": no})
    return out, vetoed


def day_change(a, now):
    d = now.astimezone(SYD).date()
    before = [h["v"] for h in a["history"] if datetime.fromisoformat(h["t"]).astimezone(SYD).date() < d]
    return value(a) - (before[-1] if before else a.get("start_cash", START_CASH))


def check(s, a, now, already):
    """The crypto risk limits. Returns the reasons to say no (empty list = OK)."""
    v, no = value(a), []
    if s["shares"] <= 0:
        no.append("Not enough cash for this trade.")
    if s["cost"] > SETTINGS["max_position_pct"] / 100 * v + 0.01:
        no.append(f"It would be over {SETTINGS['max_position_pct']:g}% of the account.")
    if s["cost"] + s["fee_in"] > a["cash"] + 1e-6:
        no.append(f"Not enough cash (${a['cash']:,.2f} free).")
    if len(a["positions"]) + already >= SETTINGS["max_open"]:
        no.append(f"Already {len(a['positions'])} open (limit {SETTINGS['max_open']}).")
    if held(a, s["ticker"]):
        no.append("You already hold it.")
    day = day_change(a, now)
    if day < -SETTINGS["daily_loss_limit_pct"] / 100 * v:
        no.append(f"Down ${-day:,.2f} today, past the {SETTINGS['daily_loss_limit_pct']:g}% daily loss limit.")
    if v < a.get("peak", v) * (1 - SETTINGS["loss_brake_pct"] / 100):
        no.append(f"More than {SETTINGS['loss_brake_pct']:g}% below the peak, so the loss brake is on.")
    return no


def why(rule, f, i):
    fam, p = rule["family"], rule["params"]
    if fam == "breakout":
        r = f"Closed above its {p['n']}-bar high" + (f" on {f['volr'][i]:.1f}x normal volume" if p.get("vol") else "")
    elif fam == "oversold":
        r = f"RSI is {f['rsi'][i]:.0f}, under {p['rsi']} (sold hard)" + (" and it just ticked up" if p.get("tick") else "")
    elif fam == "dip":
        r = f"Down {abs(f['ret10'][i]) * 100:.1f}% over the last 10 bars (a sharp drop)" + (" and it just ticked up" if p.get("tick") else "")
    elif fam == "cross":
        r = "The 20-bar average just crossed above the 50-bar"
    else:
        r = f"In an uptrend (above its {p['fast']}-bar average, which is above its {p['slow']}-bar)" + (", dipping to the 20-bar" if p.get("pull") else "")
    if rule.get("regime") == "own":
        r += ", with Bitcoin above its 200-bar average"
    return r + "."


def time_exits(a, now):
    """Positions past the rule's time limit: shown as 'Sell now' cards."""
    out = []
    for p in a["positions"]:
        if p.get("hold_bars"):
            due = datetime.fromisoformat(p["opened"]) + p["hold_bars"] * BAR.get(p.get("bar", "15m"), BAR["15m"])
            if now >= due:
                out.append(p)
    return out


def tick(a, now, data5, prices):
    """Run stops/targets and refresh marks. data5: 5-minute bars per held coin. Returns the trades made."""
    done = []
    for p in list(a["positions"]):
        if prices.get(p["ticker"]):
            p["mark"] = prices[p["ticker"]]
        t = protect(a, p, data5.get(p["ticker"]), now)
        if t:
            done.append(t)
    return done


def load_account(get, now, btc_px):
    a = get("system", DOC, None)
    if a is None:
        a = new_account(now, btc_px)
    set_bench(a, btc_px, now)
    return a


def engine_pass(get, put, now=None):
    """Called by the 5-minute engine: catch up stops and targets while the app is closed. Never alerts."""
    now = now or datetime.now(timezone.utc)
    a = get("system", DOC, None)
    if not a or not a["positions"]:
        return []
    if a.get("app_saved") and now - datetime.fromisoformat(a["app_saved"]) < timedelta(minutes=3):
        return []  # the app is open and handling it
    held_t = [p["ticker"] for p in a["positions"]]
    data5 = bars(held_t, "5m", "5d")
    prices = {t: float(df["Close"].iloc[-1]) for t, df in data5.items() if len(df)}
    done = tick(a, now, data5, prices)
    snapshot(a, now, None)
    put("system", DOC, a)
    return done
