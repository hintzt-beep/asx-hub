"""Crypto section tests: sizing, fees, live signals on finished bars, stops/targets, time exits, engine catch-up.

Run:  python -m unittest tests.test_crypto   (no network: prices are made up, Supabase is a dict)
"""
import unittest
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

import crypto


def hourly(end, closes, vol=100.0):
    idx = pd.date_range(end=end, periods=len(closes), freq="1h")
    c = pd.Series(closes, index=idx, dtype=float)
    return pd.DataFrame({"Open": c, "High": c * 1.002, "Low": c * 0.998, "Close": c, "Volume": vol}, index=idx)


NOW = datetime(2026, 12, 8, 8, 5, tzinfo=timezone.utc)
LAST_CLOSED = pd.Timestamp("2026-12-08 07:00")   # the 07:00 bar closed at 08:00; the 08:00 bar is still forming


def dropping(n=400):
    base = [100 + np.sin(i / 7) for i in range(n - 10)]
    return base + [base[-1] * (0.985 ** k) for k in range(1, 11)]   # about -14% over the last 10 hours


class Sizing(unittest.TestCase):
    def test_one_percent_risk(self):
        units = crypto.size(100.0, 95.0, 5000, 5000)
        p = crypto.plan(100.0, 95.0, None, units)
        self.assertAlmostEqual(p["max_loss"], 50.0, delta=0.5)
        self.assertLessEqual(p["cost"], 1250 + 1e-6)

    def test_fees_both_ways(self):
        a = crypto.new_account(NOW, 100000.0)
        sig = {"id": "x", "ticker": "ETH-AUD", "shares": 2.0, "stop": 90.0, "reason": "t"}
        crypto.buy(a, sig, 100.0, NOW)
        self.assertAlmostEqual(a["cash"], 5000 - 2 * 100.1 * 1.001)
        t = crypto.sell(a, a["positions"][0], 100.0, "t", NOW, "approved")
        self.assertAlmostEqual(t["pnl"], 2 * 99.9 * 0.999 - 2 * 100.1 - 2 * 100.1 * 0.001, places=6)  # round trip costs ~0.4%


class Signals(unittest.TestCase):
    def data(self, closes):
        d = {t: hourly("2026-12-08 08:00", [50.0 + i * 0.01 for i in range(400)]) for t in crypto.CRYPTO}
        d["SOL-AUD"] = hourly("2026-12-08 08:00", closes)
        return d

    def test_dip_signal_on_finished_bar(self):
        closes = dropping() + [10.0]   # the forming 08:00 bar crashes: must be ignored
        a = crypto.new_account(NOW, 100000.0)
        out, vetoed = crypto.signals(crypto.DEFAULT_RULE, self.data(closes), a, NOW)
        self.assertEqual([s["ticker"] for s in out], ["SOL-AUD"])
        s = out[0]
        self.assertAlmostEqual(s["entry"], closes[-2])
        self.assertAlmostEqual(s["stop"], s["entry"] * 0.95)
        self.assertEqual(s["hold_bars"], 8)
        self.assertIn("Down", s["reason"])
        self.assertLessEqual(s["max_loss"], 51)

    def test_taken_signal_not_shown_again(self):
        a = crypto.new_account(NOW, 100000.0)
        out, _ = crypto.signals(crypto.DEFAULT_RULE, self.data(dropping() + [10.0]), a, NOW)
        crypto.buy(a, out[0], out[0]["entry"], NOW)
        crypto.sell(a, a["positions"][0], out[0]["entry"], "t", NOW, "approved")
        self.assertEqual(crypto.signals(crypto.DEFAULT_RULE, self.data(dropping() + [10.0]), a, NOW)[0], [])

    def test_max_open_veto(self):
        a = crypto.new_account(NOW, 100000.0)
        for t in ("BTC-AUD", "ETH-AUD", "XRP-AUD", "BNB-AUD"):
            crypto.buy(a, {"id": t, "ticker": t, "shares": 1.0, "stop": 9.0, "reason": "t"}, 10.0, NOW)
        out, vetoed = crypto.signals(crypto.DEFAULT_RULE, self.data(dropping() + [10.0]), a, NOW)
        self.assertEqual(out, [])
        self.assertIn("limit 4", vetoed[0]["veto"][0])


class Exits(unittest.TestCase):
    def setUp(self):
        self.a = crypto.new_account(NOW, 100000.0)
        crypto.buy(self.a, {"id": "s", "ticker": "SOL-AUD", "shares": 10.0, "stop": 95.0, "target": 104.0, "reason": "t", "hold_bars": 8,
                            "bar_len": "1h"}, 100.0, NOW)
        self.pos = self.a["positions"][0]

    def bars5(self, lows, highs):
        idx = [pd.Timestamp(NOW) + timedelta(minutes=5 * (k + 1)) for k in range(len(lows))]
        return pd.DataFrame({"Open": [100.0] * len(lows), "High": highs, "Low": lows, "Close": [100.0] * len(lows)}, index=idx)

    def test_stop(self):
        t = crypto.protect(self.a, self.pos, self.bars5([99, 94, 99], [101, 101, 101]), NOW)
        self.assertEqual((t["how"], round(t["price"], 4)), ("stop", round(95 * 0.999, 4)))

    def test_stop_with_plain_utc_bars(self):
        df = self.bars5([99, 94, 99], [101, 101, 101])
        df.index = df.index.tz_convert("UTC").tz_localize(None)   # how the live price feed delivers crypto bars
        t = crypto.protect(self.a, self.pos, df, NOW)
        self.assertEqual(t["how"], "stop")

    def test_target(self):
        t = crypto.protect(self.a, self.pos, self.bars5([99, 99, 99], [101, 105, 101]), NOW)
        self.assertEqual(t["how"], "target")
        self.assertGreater(t["pnl"], 0)

    def test_time_exit(self):
        self.assertEqual(crypto.time_exits(self.a, NOW + timedelta(hours=7)), [])
        self.assertEqual(len(crypto.time_exits(self.a, NOW + timedelta(hours=8))), 1)

    def test_engine_waits_while_app_is_open(self):
        db = {f"system/{crypto.DOC}": dict(self.a, app_saved=NOW.isoformat())}
        get = lambda o, n, d: db.get(f"{o}/{n}", d)
        put = lambda o, n, v: db.__setitem__(f"{o}/{n}", v)
        self.assertEqual(crypto.engine_pass(get, put, NOW + timedelta(minutes=1)), [])


if __name__ == "__main__":
    unittest.main()
