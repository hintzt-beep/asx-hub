"""Iron Paw tests: fees, sizing, the risk check, the scanner, the engine's approve/fill/stop/expiry flow, alerts and the backtest.

Run:  python -m unittest tests.test_ironpaw
No network: Supabase is a dict, prices are made up, and pushes are captured.
"""
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

DB = {}
_store = types.ModuleType("store")
_store.get = lambda o, n, d: DB.get(f"{o}/{n}", d)
_store.put = lambda o, n, v: DB.__setitem__(f"{o}/{n}", __import__("copy").deepcopy(v))
sys.modules["store"] = _store

import account  # noqa: E402
import scanner as _sc  # noqa: E402
LIVE_RULE = {"id": "test-rsi35", "family": "oversold", "params": {"rsi": 35, "tick": False, "trend": False}, "regime": "",
             "exit": {"stop": 0.05, "target": None, "trail": None, "hold": None}, "evidence": "weak"}  # a rule the made-up falls trigger
import alerter  # noqa: E402
import backtest  # noqa: E402
import notify  # noqa: E402
import risk  # noqa: E402
import scanner  # noqa: E402
import strategy_lab as lab  # noqa: E402
from data import BENCH, SYD, UNIVERSE as STOCKS  # noqa: E402

S = risk.settings()
REAL_PUSH = notify.push  # kept before the engine tests swap in a capture


def syd(y, m, d, hh, mm):
    return datetime(y, m, d, hh, mm, tzinfo=SYD).astimezone(timezone.utc)


def daily(end_day, closes, vol=1e6):
    idx = pd.bdate_range(end=pd.Timestamp(end_day), periods=len(closes))
    c = pd.Series(closes, index=idx, dtype=float)
    return pd.DataFrame({"Open": c, "High": c * 1.005, "Low": c * 0.995, "Close": c, "Volume": vol}, index=idx)


def falling(n=300, start=100.0, drop_days=12):
    """Flat-ish history, then a sharp fall so RSI ends well under 35."""
    base = [start + np.sin(i / 5) for i in range(n - drop_days)]
    return base + [base[-1] * (0.97 ** k) for k in range(1, drop_days + 1)]


class FakeMarket:
    def __init__(self, day, prices, intraday=None, open_=True, fresh=True):
        self.day, self.p, self.intra, self.open_, self.is_fresh = day, prices, intraday or {}, open_, fresh
        self.daily_map = {}

    def daily(self, t):
        return self.daily_map.get(t)

    def intraday(self, t):
        return self.intra.get(t)

    def price(self, t):
        return self.p.get(t)

    def fresh(self, t, now):
        return self.is_fresh

    def traded_today(self, now):
        return True


class Pushes:
    def __init__(self):
        self.sent = []

    def __call__(self, title, body, tags="bell", priority="default", actions=True):
        self.sent.append((title, body))
        return True


class FeesAndSizing(unittest.TestCase):
    def test_commsec_tiers(self):
        self.assertEqual([account.commsec(x) for x in (500, 1000, 1001, 3000, 5000, 10000)], [5, 5, 10, 10, 19.95, 19.95])
        self.assertIsNone(account.commsec(10001))

    def test_size_caps_loss_at_one_percent(self):
        shares = risk.size(45.0, 42.75, 10000, 10000, S)
        plan = risk.plan(45.0, 42.75, None, shares)
        self.assertGreater(shares, 0)
        self.assertLessEqual(plan["max_loss"], 100 * 1.05)
        self.assertLessEqual(plan["cost"], 2500)

    def test_size_respects_max_position(self):
        shares = risk.size(10.0, 9.99, 10000, 10000, S)  # tiny stop distance would mean a huge position
        self.assertLessEqual(shares * 10.0 * 1.001, 2500 + 1e-6)

    def test_rr(self):
        p = risk.plan(10.0, 9.0, 12.0, 100)
        self.assertAlmostEqual(p["rr"], round(p["reward"] / p["max_loss"], 2))


def rec_for(t, entry=45.0, stop=42.75, cash=10000.0):
    shares = risk.size(entry, stop, 10000, cash, S)
    r = {"id": f"x-{t}", "side": "BUY", "ticker": t, "entry": entry, "limit": entry * 1.02, "stop": stop, "target": None,
         "shares": shares, "reason": "test", "valid_until": "2099-01-01T00:00:00+00:00"}
    r.update(risk.plan(entry, stop, None, max(shares, 1)))
    return r


class RiskCheck(unittest.TestCase):
    def setUp(self):
        self.now = syd(2026, 12, 8, 17, 0)
        self.a = account.new_account(self.now, 100.0)

    def test_passes_normal_trade(self):
        ok, no = risk.check(rec_for("BHP.AX"), self.a, S, set(), self.now)
        self.assertTrue(ok, no)

    def test_vetoes(self):
        a = self.a
        self.assertFalse(risk.check({**rec_for("BHP.AX"), "stop": 46.0}, a, S, set(), self.now)[0])     # stop above entry
        small = dict(a, cash=200.0)
        self.assertFalse(risk.check(rec_for("BHP.AX", cash=200.0), small, S, set(), self.now)[0])        # fees over 2% / no shares
        account.buy(a, rec_for("BHP.AX"), 45.0, self.now)
        self.assertIn("You already hold it.", risk.check(rec_for("BHP.AX"), a, S, set(), self.now)[1])
        self.assertFalse(risk.check(rec_for("CBA.AX"), a, S, {"NAB.AX", "WBC.AX", "ANZ.AX", "TLS.AX", "WES.AX"}, self.now)[0])  # max 6 open
        a["peak"] = 20000.0
        self.assertTrue(any("loss brake" in x for x in risk.check(rec_for("CSL.AX"), a, S, set(), self.now)[1]))

    def test_daily_loss_limit(self):
        a = self.a
        a["history"] = [{"t": (self.now - timedelta(days=1)).isoformat(), "v": 10500.0, "b": None}]
        self.assertTrue(any("daily loss" in x for x in risk.check(rec_for("CSL.AX"), a, S, set(), self.now)[1]))


class Scanner(unittest.TestCase):
    def setUp(self):
        self.now = syd(2026, 12, 8, 17, 0)
        self.a = account.new_account(self.now, 100.0)

    def mkt(self, series_by_ticker):
        m = FakeMarket(self.now, {})
        m.daily_map = {t: daily("2026-12-08", s) for t, s in series_by_ticker.items()}
        m.daily_map[BENCH] = daily("2026-12-08", [100.0] * 300)
        return m

    def test_oversold_draft(self):
        m = self.mkt({"BHP.AX": falling(), "CBA.AX": [100.0 + i * 0.1 for i in range(300)]})
        new, vetoed = scanner.scan(m, self.a, LIVE_RULE, S, [], self.now)
        self.assertEqual([r["ticker"] for r in new], ["BHP.AX"])
        r = new[0]
        self.assertAlmostEqual(r["stop"], round(r["entry"] * 0.95, 3))
        self.assertIsNone(r["target"])
        self.assertIn("RSI", r["reason"])
        self.assertLessEqual(r["max_loss"], 105)
        self.assertEqual(r["status"], "pending")

    def test_best_signal_gets_the_last_slot(self):
        from data import UNIVERSE
        first, later = [x for x in UNIVERSE if x in ("BHP.AX", "CSL.AX")]   # list order
        weak = falling()
        up = [50.0 + i * 0.8 for i in range(294)]
        strong = up + [up[-1] * 0.95 ** k for k in range(1, 7)]  # rose much more over the 3 months before its dip
        m = self.mkt({first: weak, later: strong})
        new, vetoed = scanner.scan(m, self.a, LIVE_RULE, dict(S, max_open=1), [], self.now)
        self.assertEqual([r["ticker"] for r in new], [later])
        self.assertEqual(new[0]["rank"], "1 of 2")
        self.assertEqual([r["ticker"] for r in vetoed], [first])

    def test_default_trend_dip_rule(self):
        m = self.mkt({"BHP.AX": [100.0 + 0.3 * i for i in range(300)], "CBA.AX": [200.0 - 0.3 * i for i in range(300)]})
        new, _ = scanner.scan(m, self.a, scanner.DEFAULT_RULE, S, [], self.now)
        self.assertEqual([r["ticker"] for r in new], ["BHP.AX"])  # uptrend near its 20-day: yes; downtrend: no
        r = new[0]
        self.assertIn("uptrend", r["reason"])
        self.assertEqual(r["trail"], 0.20)
        self.assertAlmostEqual(r["stop"], round(r["entry"] * 0.95, 3))

    def test_unfinished_bar_ignored(self):
        early = syd(2026, 12, 8, 14, 0)
        df = daily("2026-12-08", [100.0] * 299 + [50.0])  # a crash on today's unfinished bar
        self.assertEqual(len(scanner.finished_bars(df, early)), 299)
        self.assertEqual(len(scanner.finished_bars(df, self.now)), 300)

    def test_recent_and_pending_skipped(self):
        m = self.mkt({"BHP.AX": falling()})
        self.assertEqual(scanner.scan(m, self.a, LIVE_RULE, S, [], self.now, recent={"BHP.AX"})[0], [])

    def test_time_exit_and_target(self):
        m = self.mkt({"BHP.AX": [100.0] * 300})
        pos = {"ticker": "BHP.AX", "shares": 10, "entry": 90.0, "entry_px": 90.0, "fees": 5.0, "stop": 80.0, "target": 99.0,
               "opened": (self.now - timedelta(days=3)).isoformat()}
        self.a["positions"] = [pos]
        new, _ = scanner.scan(m, self.a, LIVE_RULE, S, [], self.now)
        self.assertEqual(new[0]["side"], "SELL")
        self.assertIn("profit target", new[0]["reason"])
        pos["target"], pos["hold_days"], pos["opened"] = None, 5, (self.now - timedelta(days=20)).isoformat()
        new, _ = scanner.scan(m, self.a, LIVE_RULE, S, [], self.now)
        self.assertIn("trading days", new[0]["reason"])


class Engine(unittest.TestCase):
    """The 5-minute engine end to end: evening scan -> alert -> approve -> fill -> stop -> summary."""

    def setUp(self):
        DB.clear()
        DB["system/active_rule"] = LIVE_RULE
        self.pushes = Pushes()
        notify.push = self.pushes
        self.series = {"BHP.AX": falling()}

    def run_at(self, now, price=None, intraday=None, open_=False):
        day = now.astimezone(SYD).date().isoformat()
        m = FakeMarket(now, {BENCH: 100.0, "BHP.AX": price or self.series["BHP.AX"][-1]}, intraday, open_)
        m.daily_map = {"BHP.AX": daily(day, self.series["BHP.AX"]), BENCH: daily(day, [100.0] * 300)}
        alerter.Market = lambda: m
        alerter.asx_open = lambda n: open_
        alerter.run(now)
        return DB["system/ironpaw_account"], DB["system/recommendations"]["items"]

    def test_full_flow(self):
        eve = syd(2026, 12, 8, 17, 0)
        a, recs = self.run_at(eve)
        self.assertEqual(a["cash"], 10000.0)
        self.assertIsNotNone(a["bench"])
        self.assertEqual(len(recs), 1)
        r = recs[0]
        titles = [t for t, _ in self.pushes.sent]
        self.assertIn("IRON PAW - BUY - BHP", titles)
        self.assertIn("IRON PAW - daily summary", titles)
        body = dict(self.pushes.sent)["IRON PAW - BUY - BHP"]
        self.assertIn("incl. CommSec fees", body)
        self.assertIn("stop-loss conditional order", body)

        n = len(self.pushes.sent)
        self.run_at(eve + timedelta(minutes=10))            # same evening: no second scan, no second summary
        self.assertEqual(len(self.pushes.sent), n)

        DB["system/decisions"] = {r["id"]: {"decision": "approve", "time": eve.isoformat()}}
        nxt = syd(2026, 12, 9, 10, 30)
        a, recs = self.run_at(nxt, price=r["limit"] * 1.05, open_=True)   # gapped above the limit: waits
        self.assertEqual(recs[0]["status"], "approved")
        self.assertIn("above your limit", recs[0]["note"])
        a, recs = self.run_at(nxt + timedelta(minutes=5), price=r["entry"], open_=True)
        self.assertEqual(recs[0]["status"], "filled")
        self.assertEqual(len(a["positions"]), 1)
        self.assertAlmostEqual(a["cash"], 10000 - r["shares"] * r["entry"] * 1.001 - account.commsec(r["shares"] * r["entry"] * 1.001), places=6)

        # stop loss hit on a 5-minute bar: sold by itself, at the stop
        t0 = nxt + timedelta(minutes=10)
        bars = pd.DataFrame({"Open": [r["entry"], r["entry"]], "High": [r["entry"]] * 2, "Low": [r["entry"], r["stop"] - 0.01],
                             "Close": [r["entry"], r["stop"]]}, index=[pd.Timestamp(t0), pd.Timestamp(t0 + timedelta(minutes=5))])
        a, recs = self.run_at(t0 + timedelta(minutes=10), price=r["stop"], intraday={"BHP.AX": bars}, open_=True)
        self.assertEqual(a["positions"], [])
        sell = a["trades"][-1]
        self.assertEqual((sell["side"], sell["how"]), ("SELL", "stop"))
        self.assertAlmostEqual(sell["price"], r["stop"] * 0.999)
        self.assertLess(sell["pnl"], 0)
        self.assertGreater(sell["pnl"], -r["max_loss"] - 0.01)

    def test_lock_profit_then_trailing_sale_alerts(self):
        start = syd(2026, 12, 9, 10, 0)
        a = account.new_account(start, 100.0)
        rec = {"id": "r1", "ticker": "BHP.AX", "shares": 20, "stop": 95.0, "trail": 0.20, "reason": "test"}
        account.buy(a, rec, 100.0, start)
        DB["system/ironpaw_account"] = a
        DB["system/active_rule"] = dict(LIVE_RULE, paused=True)

        def bars(t0, prices):
            idx = [pd.Timestamp(t0 + timedelta(minutes=5 * k)) for k in range(len(prices))]
            return pd.DataFrame({"Open": prices, "High": prices, "Low": prices, "Close": prices}, index=idx)
        t1 = start + timedelta(minutes=30)
        self.run_at(t1 + timedelta(minutes=60), price=125.0, intraday={"BHP.AX": bars(t1, [110.0, 120.0, 125.0, 125.0])}, open_=True)
        titles = [t for t, _ in self.pushes.sent]
        self.assertEqual(titles.count("IRON PAW - LOCK IN PROFIT - BHP"), 1)
        pos = DB["system/ironpaw_account"]["positions"][0]
        self.assertAlmostEqual(pos["stop"], 100.0)  # 20% below the 125 high, so the stop has risen from 95 to 100
        self.run_at(t1 + timedelta(minutes=65), price=125.0, intraday={"BHP.AX": bars(t1, [110.0, 120.0, 125.0, 125.0])}, open_=True)
        self.assertEqual([t for t, _ in self.pushes.sent].count("IRON PAW - LOCK IN PROFIT - BHP"), 1)  # only once
        t2 = t1 + timedelta(minutes=20)
        self.run_at(t2 + timedelta(minutes=60), price=95.0, intraday={"BHP.AX": bars(t1, [110.0, 120.0, 125.0, 125.0, 99.0, 95.0])}, open_=True)
        self.assertIn("IRON PAW - SOLD - BHP", [t for t, _ in self.pushes.sent])
        self.assertEqual(DB["system/ironpaw_account"]["positions"], [])
        body = dict(self.pushes.sent)["IRON PAW - SOLD - BHP"]
        self.assertIn("trailing stop sold 20 shares", body)

    def test_reject_and_expiry(self):
        eve = syd(2026, 12, 8, 17, 0)
        _, recs = self.run_at(eve)
        DB["system/decisions"] = {recs[0]["id"]: {"decision": "reject", "time": eve.isoformat()}}
        _, recs = self.run_at(eve + timedelta(minutes=5))
        self.assertEqual(recs[0]["status"], "rejected")
        DB.clear()
        DB["system/active_rule"] = LIVE_RULE
        _, recs = self.run_at(eve)
        _, recs = self.run_at(syd(2026, 12, 10, 9, 0))      # past "next trading day close"
        self.assertEqual(recs[0]["status"], "expired")

    def test_no_scan_before_close_or_without_data(self):
        _, recs = self.run_at(syd(2026, 12, 8, 15, 0))
        self.assertEqual(recs, [])


class BusyWindow(unittest.TestCase):
    def test_window(self):
        self.assertTrue(alerter.busy_window(syd(2026, 12, 9, 12, 34)))
        self.assertTrue(alerter.busy_window(syd(2026, 12, 9, 16, 45)))
        self.assertFalse(alerter.busy_window(syd(2026, 12, 9, 9, 0)))
        self.assertFalse(alerter.busy_window(syd(2026, 12, 9, 17, 30)))
        self.assertFalse(alerter.busy_window(syd(2026, 12, 12, 12, 0)))  # Saturday

    def test_loop_stops_outside_window(self):
        calls = []
        old_run, old_crypto, old_win = alerter.run, alerter.run_crypto, alerter.busy_window
        alerter.run, alerter.run_crypto = (lambda now=None: calls.append("run")), (lambda now: None)
        alerter.busy_window = lambda now: False
        try:
            alerter.loop(every=1)
        finally:
            alerter.run, alerter.run_crypto, alerter.busy_window = old_run, old_crypto, old_win
        self.assertEqual(calls, ["run"])


class Paused(unittest.TestCase):
    def test_paused_rule_drafts_no_buys(self):
        now = syd(2026, 12, 8, 17, 0)
        m = FakeMarket(now, {})
        m.daily_map = {"BHP.AX": daily("2026-12-08", falling()), BENCH: daily("2026-12-08", [100.0] * 300)}
        self.assertEqual(scanner.scan(m, account.new_account(now, 100.0), dict(LIVE_RULE, paused=True), S, [], now), ([], []))

    def test_default_rule_is_on_and_labelled(self):
        self.assertFalse(scanner.DEFAULT_RULE.get("paused"))
        self.assertIn(scanner.DEFAULT_RULE["evidence"], scanner.EVIDENCE)


class Alerts(unittest.TestCase):
    def test_buttons(self):
        import os
        import urllib.request
        sent = {}

        class R:
            def __init__(self, url, data, headers):
                sent.update(headers)
        old, notify.urllib.request.Request = urllib.request.Request, R
        old_open, notify.urllib.request.urlopen = urllib.request.urlopen, lambda *a, **k: None
        os.environ.update(NTFY_TOPIC_TY="t", IRONPAW_URL="https://example.streamlit.app")
        try:
            REAL_PUSH("x", "y")
        finally:
            notify.urllib.request.Request, notify.urllib.request.urlopen = old, old_open
        self.assertIn("Open Iron Paw, https://example.streamlit.app", sent["Actions"])
        self.assertIn("Open CommSec", sent["Actions"])
        os.environ.pop("IRONPAW_URL")
        REAL_PUSH_NO_URL = REAL_PUSH
        notify.urllib.request.Request, notify.urllib.request.urlopen = R, lambda *a, **k: None
        try:
            REAL_PUSH_NO_URL("x", "y")
        finally:
            notify.urllib.request.Request, notify.urllib.request.urlopen = old, old_open
        self.assertIn("Open Iron Paw, ironpaw://open", sent["Actions"])



class LabNoPeeking(unittest.TestCase):
    def test_same_day_entries_not_chosen_by_exit(self):
        """With one free slot, the trade taken on a busy day must not depend on which one ends sooner."""
        old = lab.MAX_OPEN
        lab.MAX_OPEN = 1
        try:
            quick = (10, 11, 100.0, 110.0, 2)   # would win if ties were broken by exit day
            slow = (10, 40, 100.0, 90.0, 1)     # neutral tie key says this one goes first
            self.assertEqual(lab.portfolio([quick, slow], "commsec", 0, 100)["return_pct"] < 0, True)
            self.assertEqual(lab.portfolio([slow, quick], "commsec", 0, 100)["return_pct"] < 0, True)
        finally:
            lab.MAX_OPEN = old


class Backtest(unittest.TestCase):
    def test_runs_on_made_up_prices(self):
        prices = lab.load_synthetic(STOCKS, BENCH, days=1200, seed=3)
        out = backtest.run(prices, LIVE_RULE)
        self.assertIn(out["verdict"], ("holds up", "does not hold up"))
        self.assertEqual(out["shares"], len(STOCKS))
        self.assertIn("test", out["result"])


if __name__ == "__main__":
    unittest.main()
