import os, sys
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import fake_store; sys.modules["store"] = fake_store
sys.path.insert(0, os.getcwd())
import account, risk
from data import next_trading_close
now = datetime.now(timezone.utc); s = risk.settings()
a = account.new_account(now - timedelta(days=9), 113.0)
def rec(t, e, stop, days, status, note=None, trail=0.2):
    sh = risk.size(e, stop, account.value(a), a["cash"], s)
    r = {"id": f"d{days}-{t}", "side": "BUY", "ticker": t, "name": t[:3], "entry": e, "limit": round(e * 1.02, 2), "stop": stop, "target": None, "trail": trail,
         "hold_days": None, "shares": sh, "created": (now - timedelta(days=days)).isoformat(), "valid_until": (now - timedelta(days=days - 1)).isoformat(),
         "reason": "In an uptrend (above its 20-day average, which is above its 50-day and rising) and it has dipped back to near the 20-day. Rule: ...",
         "evidence": "unproven", "status": status, "rule_id": "x"}
    r.update(risk.plan(e, stop, None, sh)); r["risk_pct_of_account"] = round(r["max_loss"] / 10000 * 100, 2)
    if note: r["note"] = note
    return r
r1 = rec("CBA.AX", 155.0, 147.25, 8, "filled"); account.buy(a, r1, 155.3, now - timedelta(days=7)); r1["filled"] = (now - timedelta(days=7)).isoformat()
a["positions"][0]["mark"] = 161.2
r2 = rec("TLS.AX", 4.5, 4.275, 6, "filled"); account.buy(a, r2, 4.51, now - timedelta(days=5))
pos = account.held(a, "TLS.AX"); account.sell(a, pos, 4.27, "Stop loss hit at $4.27: your stop-loss order sold it to cap the loss.", now - timedelta(days=2), "stop")
r3 = rec("WBC.AX", 38.0, 36.1, 4, "rejected"); r4 = rec("TCL.AX", 14.0, 13.3, 3, "expired", "Expired before it was approved.")
r5 = rec("XRO.AX", 150.0, 142.5, 0, "pending"); r5["valid_until"] = next_trading_close(now).isoformat()
D = {r1["id"]: {"decision": "approve", "time": (now - timedelta(days=8, hours=-2)).isoformat()},
     r2["id"]: {"decision": "approve", "time": (now - timedelta(days=6, hours=-3)).isoformat()},
     r3["id"]: {"decision": "reject", "time": (now - timedelta(days=4, hours=-1)).isoformat()},
     r5["id"]: {"decision": "approve", "time": now.isoformat()}}
fake_store.put("system", account.DOC, a); fake_store.put("system", "recommendations", {"items": [r1, r2, r3, r4, r5]}); fake_store.put("system", "decisions", D)
print("ok")
