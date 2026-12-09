"""Iron Paw engine: one pass every 5 minutes (GitHub Actions runs `python alerter.py --once`). Paper money only.

It hands work between the agents and never does their jobs:
  data.py     prices and the market clock
  scanner.py  drafts recommendations from the active Strategy Lab rule (once each trading evening)
  risk.py     sizes and vetoes drafts
  account.py  paper fills, stops, the VAS benchmark
  notify.py   phone alerts
Nothing is bought or sold without your Approve in the app, except a stop loss (the conditional order you set in
CommSec). The app only writes your decisions (system/decisions); this engine never writes them.
"""
import sys
from datetime import datetime, timedelta, timezone

import account
import notify
import risk
import scanner
from data import BENCH, SCAN_AFTER, SYD, Market, asx_open
from store import get, put

KEEP_RECS = 200


def load():
    """Account, recommendations, decisions, settings and the active rule. Raises if Supabase can't be read,
    so a failed load never replaces saved data with fresh data."""
    a = get("system", account.DOC, None)
    recs = (get("system", "recommendations", None) or {}).get("items", [])
    decisions = get("system", "decisions", None) or {}
    s = risk.settings(get("system", "settings", None))
    rule = get("system", "active_rule", None) or scanner.DEFAULT_RULE
    return a, recs, decisions, s, rule


def apply_decisions(recs, decisions, now):
    """Your Approve/Reject from the app, then expiry for anything left past its time."""
    for r in recs:
        d = decisions.get(r["id"])
        if r["status"] == "pending" and d:
            r["status"] = "approved" if d.get("decision") == "approve" else "rejected"
            r["decided"] = d.get("time")
        if r["status"] in ("pending", "approved") and now > datetime.fromisoformat(r["valid_until"]):
            r["note"] = "Expired before it was approved." if r["status"] == "pending" else "Expired: the price never came back to your limit."
            r["status"] = "expired"


def fill_approved(a, recs, mkt, s, now, done):
    """Approved recommendations fill at the delayed market price while the ASX is open."""
    pending_buys = {r["ticker"] for r in recs if r["side"] == "BUY" and r["status"] in ("pending", "approved")}
    for r in [r for r in recs if r["status"] == "approved"]:
        px = mkt.price(r["ticker"])
        if not px:
            continue
        if r["side"] == "SELL":
            pos = account.held(a, r["ticker"])
            if not pos:
                r["status"], r["note"] = "cancelled", "Already sold by the stop loss."
                continue
            done.append(account.sell(a, pos, px, r["reason"], now, "approved"))
            r["status"], r["filled"] = "filled", now.isoformat()
            continue
        if px > r["limit"]:
            r["note"] = f"Waiting: ${px:,.2f} is above your limit of ${r['limit']:,.2f}."
            continue
        ok, no = risk.check(r, a, s, pending_buys - {r["ticker"]} - {x["ticker"] for x in a["positions"]}, now)
        if not ok:
            r["status"], r["note"] = "cancelled", "Risk check failed at fill time: " + " ".join(no)
            continue
        t, why = account.buy(a, r, px, now)
        if t:
            done.append(t)
            r["status"], r["filled"] = "filled", now.isoformat()
        else:
            r["status"], r["note"] = "cancelled", why


def run_crypto(now):
    """Crypto stops and targets while the app is closed (the app handles them while it's open). No phone alerts."""
    try:
        import crypto
        for t in crypto.engine_pass(get, put, now):
            print("Crypto", t["side"], t["ticker"], f"${t['price']:,.4g}", t["reason"])
    except Exception as e:
        print("Crypto pass failed:", e)


def run(now=None):
    now = now or datetime.now(timezone.utc)
    try:
        a, recs, decisions, s, rule = load()
    except Exception as e:
        print("Load failed, nothing changed:", e)
        return
    mkt = Market()
    vas_px = mkt.price(BENCH)
    if a is None:
        a = account.new_account(now, vas_px)
    account.set_bench(a, vas_px, now)
    apply_decisions(recs, decisions, now)

    done = []
    if asx_open(now) and mkt.fresh(BENCH, now):
        for pos in list(a["positions"]):
            px = mkt.price(pos["ticker"])
            if px is not None:
                pos["mark"] = px
            t = account.protect(a, pos, mkt.intraday(pos["ticker"]), now)
            if t:
                done.append(t)
                for r in recs:
                    if r["ticker"] == pos["ticker"] and r["side"] == "SELL" and r["status"] in ("pending", "approved"):
                        r["status"], r["note"] = "cancelled", "Already sold by the stop loss."
        fill_approved(a, recs, mkt, s, now, done)

    new, vetoed = [], []
    today = now.astimezone(SYD).date().isoformat()
    if now.astimezone(SYD).time() >= SCAN_AFTER and a.get("last_scan_day") != today and mkt.traded_today(now):
        pending = [r for r in recs if r["status"] in ("pending", "approved")]
        week_ago = now - timedelta(days=7)
        recent = {r["ticker"] for r in recs if r["side"] == "BUY" and datetime.fromisoformat(r["created"]) > week_ago}
        try:
            new, vetoed = scanner.scan(mkt, a, rule, s, pending, now, recent)
        except Exception as e:
            print("Scan failed:", e)
        a["last_scan_day"] = today
        a["last_vetoed"] = [{k: v.get(k) for k in ("ticker", "entry", "stop", "shares", "veto", "reason")} for v in vetoed][-20:]
        recs.extend(new)

    lock = [p for p in a["positions"] if p.get("trail_on") and not p.get("trail_alerted")]
    for p in lock:
        p["trail_alerted"] = now.isoformat()  # saved before the push, so it is only ever sent once
    account.snapshot(a, now, vas_px)
    try:
        put("system", account.DOC, a)
        put("system", "recommendations", {"items": recs[-KEEP_RECS:]})
    except Exception as e:
        print("Save failed, no alerts sent:", e)
        return

    for t in done:
        print(now.astimezone(SYD).strftime("%H:%M"), t["side"], t["ticker"], t["shares"], f"${t['price']:,.2f}", t["reason"])
        if t["side"] == "SELL" and t.get("how") == "stop":
            notify.sold(t)
    for p in lock:
        print("Lock in profit:", p["ticker"], f"stop now ${p['stop']:,.2f}")
        notify.lock_profit(p)
    v = account.value(a)
    for r in new:
        print("Signal:", r["id"], r["shares"], "shares")
        notify.recommendation(r, v)
    for r in vetoed:
        print("Vetoed:", r["ticker"], " ".join(r["veto"]))
    if a["last_scan_day"] == today and a.get("last_summary_day") != today:
        trades_today = [t for t in a["trades"] if datetime.fromisoformat(t["time"]).astimezone(SYD).date().isoformat() == today]
        bv = account.bench_value(a, vas_px)
        waiting = sum(1 for r in recs if r["status"] == "pending")
        a["last_summary_day"] = today
        try:
            put("system", account.DOC, a)  # saved first, so a retry never double-sends
            notify.summary(v, account.pct(bv) if bv else None, account.pct(v), waiting, trades_today,
                           sum(1 for t in trades_today if t.get("how") == "stop"))
        except Exception as e:
            print("Summary failed:", e)


def busy_window(now):
    """Weekdays 9:55am to 4:50pm Sydney: market hours plus the closing auction and the evening scan."""
    s = now.astimezone(SYD)
    return s.weekday() < 5 and (9, 55) <= (s.hour, s.minute) <= (16, 50)


def loop(max_minutes=345, every=300):
    """GitHub delays scheduled runs by hours, so once a run starts during the busy window it keeps going: one pass every
    5 minutes until the window ends (or ~5h45m, under GitHub's 6-hour job limit; the next queued run carries on)."""
    import time
    start = time.time()
    while True:
        now = datetime.now(timezone.utc)
        run(now)
        run_crypto(now)
        if not busy_window(datetime.now(timezone.utc)) or time.time() - start > max_minutes * 60:
            return
        time.sleep(every - (time.time() - start) % every)


if __name__ == "__main__":
    if "--loop" in sys.argv:
        loop()
    elif "--once" in sys.argv:
        run()
        run_crypto(datetime.now(timezone.utc))
    else:
        print("Run with --once (GitHub Actions runs it every 5 minutes).")
