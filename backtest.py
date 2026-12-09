"""Backtest of the active rule: replays the rule the scanner uses on ~6 years of real ASX daily prices with the
Strategy Lab's engine (next-day-open fills, 0.1% slippage, CommSec fees, stops checked on each day's low), split into
practice (first 70%) and an unseen test period, against Buy and Hold VAS. It also runs 40 luck copies (the same
signals moved to random dates) so you can see whether the result beats luck.

Note: the lab sizes every position at 25% of the account (max 4 open); the live account sizes by risk per trade.
  python backtest.py            real prices, saved to system/backtest_results
  python backtest.py --no-save
"""
import argparse
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import risk
import scanner
import strategy_lab as lab
from data import BENCH, UNIVERSE as STOCKS

LUCK_COPIES = 40


def build(prices, rule):
    bench = prices.get(BENCH)
    if bench is None:
        raise RuntimeError(f"No price data for {BENCH}.")
    regimes = {"own": bench["Close"] > bench["Close"].rolling(200).mean()}
    data = {}
    for t in STOCKS:
        df = prices.get(t)
        if df is None or len(df) < 260:
            continue
        data[t] = {"O": df["Open"].values, "H": df["High"].values, "L": df["Low"].values, "C": df["Close"].values,
                   "idx": df.index.values.astype("datetime64[D]").astype(np.int64), "F": lab.features(df, regimes)}
    days = np.unique(np.concatenate([d["idx"] for d in data.values()]))
    days = days[days >= days[0] + 200]
    t0, t1 = int(days[0]), int(days[-1]) + 1
    split = int(days[int(len(days) * lab.PRACTICE)])
    mid = int(days[int(len(days) * (lab.PRACTICE + (1 - lab.PRACTICE) / 2))])
    return bench, {"data": data, "fees": {"commsec": None}, "t0": t0, "split": split, "mid": mid, "t1": t1}


def run(prices, rule, rank="hash"):
    bench, payload = build(prices, rule)
    payload["rank"] = rank
    lab.init_worker(payload)
    spec = (rule["family"], rule["params"], rule.get("regime", ""), rule["exit"])
    _, res = lab.run_one((0, *spec, 0))
    copies = [lab.run_one((0, *spec, k))[1]["commsec"]["test"]["return_pct"] for k in range(1, LUCK_COPIES + 1)]
    d = lab.day_s
    t0, split, mid, t1 = payload["t0"], payload["split"], payload["mid"], payload["t1"]
    end = pd.Timestamp(d(t1 - 1)) + pd.Timedelta(days=1)
    bh = {"practice": lab.buy_and_hold(bench, "commsec", pd.Timestamp(d(t0)), pd.Timestamp(d(split))),
          "test": lab.buy_and_hold(bench, "commsec", pd.Timestamp(d(split)), end),
          "test_a": lab.buy_and_hold(bench, "commsec", pd.Timestamp(d(split)), pd.Timestamp(d(mid))),
          "test_b": lab.buy_and_hold(bench, "commsec", pd.Timestamp(d(mid)), end)}
    r = res["commsec"]
    luck_bar = float(np.percentile(copies, lab.LUCK_PCTL))
    beats = {k: r[k]["return_pct"] > (bh[k] or 0) for k in ("practice", "test", "test_a", "test_b")}
    return {"run": datetime.now(timezone.utc).isoformat(), "rule": rule, "plain": scanner.plain(rule),
            "period": {"start": d(t0), "split": d(split), "mid": d(mid), "end": d(t1 - 1)}, "shares": len(payload["data"]),
            "result": r, "buy_and_hold": bh, "luck_bar_test_pct": round(luck_bar, 2), "beats_buy_and_hold": beats,
            "beats_luck": r["test"]["return_pct"] > luck_bar,
            "verdict": ("holds up" if all(beats.values()) and r["test"]["return_pct"] > luck_bar
                        else "does not hold up")}  # must beat VAS in practice, the test and both halves of it, and beat luck


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-save", action="store_true")
    ap.add_argument("--compare", action="store_true", help="signal order (list vs best first) x 4 or 6 slots; prints, saves nothing")
    a = ap.parse_args()
    from store import get
    rule = get("system", "active_rule", None) or scanner.DEFAULT_RULE
    if a.compare:
        print("Saved risk settings in use:", risk.settings(get("system", "settings", None)))
        prices = lab.load_real(STOCKS, BENCH)
        for slots in (4, 6):
            for rank in ("hash", "momentum"):
                lab.MAX_OPEN, lab.MAX_POS = slots, min(0.25, 1 / slots)
                out = run(prices, rule, rank)
                r, bh = out["result"], out["buy_and_hold"]
                print(f"{slots} slots, {'best first' if rank == 'momentum' else 'list order'}: "
                      f"practice {r['practice']['return_pct']:+.1f}% vs VAS {bh['practice']:+.1f}% | "
                      f"test {r['test']['return_pct']:+.1f}% (halves {r['test_a']['return_pct']:+.1f}/{r['test_b']['return_pct']:+.1f}, "
                      f"worst drop {r['test']['max_drop_pct']}%, {r['test']['trades']} trades) vs VAS {bh['test']:+.1f}%, "
                      f"luck bar {out['luck_bar_test_pct']:+.1f}% -> {out['verdict']}")
        return
    out = run(lab.load_real(STOCKS, BENCH), rule)
    r, bh = out["result"], out["buy_and_hold"]
    print(out["plain"])
    print(f"Practice {r['practice']['return_pct']:+.1f}% ({r['practice']['trades']} trades) vs VAS {bh['practice']:+.1f}%")
    print(f"Test {r['test']['return_pct']:+.1f}% ({r['test']['trades']} trades, worst drop {r['test']['max_drop_pct']}%) vs VAS {bh['test']:+.1f}%,"
          f" luck bar {out['luck_bar_test_pct']:+.1f}%. Verdict: {out['verdict']}.")
    if not a.no_save:
        from store import put
        put("system", "backtest_results", json.loads(json.dumps(out, default=str)))
        print("Saved to system/backtest_results")


if __name__ == "__main__":
    main()
