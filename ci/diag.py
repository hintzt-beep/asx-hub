"""CI only: find suspicious price jumps in the lab's real data."""
import json, os, sys
sys.path.insert(0, os.getcwd())
import numpy as np, strategy_lab as lab
from data import UNIVERSE, BENCH
prices = lab.load_real(UNIVERSE, BENCH)
out = {"loaded": len(prices), "missing": [t for t in UNIVERSE if t not in prices], "suspects": {}}
for t, df in prices.items():
    c = df["Close"]; r = c / c.shift(1)
    big = r[(r > 2.0) | (r < 0.5)]
    if len(big):
        rows = []
        for d, x in big.items():
            i = c.index.get_loc(d)
            rows.append({"date": str(d.date()), "ratio": round(float(x), 3), "before": round(float(c.iloc[i - 1]), 4), "after": round(float(c.iloc[i]), 4),
                         "5d_later": round(float(c.iloc[min(i + 5, len(c) - 1)]), 4)})
        out["suspects"][t] = {"count": len(rows), "first": str(df.index[0].date()), "jumps": rows[:8]}
    hi = (df["High"] / df["Close"]).max(); lo = (df["Low"] / df["Close"]).min()
    if hi > 1.5 or lo < 0.5:
        out["suspects"].setdefault(t, {"count": 0, "jumps": []})["bar_range"] = [round(float(hi), 2), round(float(lo), 2)]
turn = {t: float((df["Close"] * df["Volume"]).tail(250).median()) for t, df in prices.items()}
out["low_turnover"] = sorted([(t, round(v)) for t, v in turn.items() if v < 1e6], key=lambda x: x[1])
json.dump(out, open("diag.json", "w"), indent=1)
print(len(out["suspects"]), "suspects")
