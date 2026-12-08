"""CI only: the crypto engine on REAL yfinance prices (fake database, no orders)."""
import json, os, sys, traceback
from datetime import datetime, timezone
sys.path.insert(0, os.getcwd())
import crypto
now = datetime.now(timezone.utc); out = {}
try:
    d = crypto.bars(crypto.CRYPTO, "1h", "60d")
    out["coins"] = {t: [len(df), str(df.index[-1]), float(df["Close"].iloc[-1])] for t, df in d.items()}
    a = crypto.new_account(now, out["coins"].get("BTC-AUD", [0, 0, None])[2])
    sigs, vet = crypto.signals(crypto.DEFAULT_RULE, d, a, now)
    out["signals"] = sigs; out["vetoed"] = vet
    five = crypto.bars(["BTC-AUD", "ETH-AUD"], "5m", "2d")
    out["five"] = {t: [len(df), str(df.index[-1])] for t, df in five.items()}
    if sigs:
        s = sigs[0]; t, _ = crypto.buy(a, s, s["entry"], now)
        out["fill"] = t; out["tick"] = crypto.tick(a, now, crypto.bars([s["ticker"]], "5m", "2d"), {})
except Exception:
    out["error"] = traceback.format_exc()
json.dump(out, open("live_crypto.json", "w"), indent=1, default=str)
print("error" if "error" in out else "ok", len(out.get("coins", {})), "coins,", len(out.get("signals", [])), "signals")
