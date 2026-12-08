"""Coach agent: a weekly review of the paper account in plain English. It explains what's working and suggests up to
3 small changes for you to approve or dismiss in the app. It never trades and never changes a rule itself.

Every number comes from Python (the account, the backtest and the Strategy Lab); the AI (Claude Sonnet) only writes it up.
  python coach.py        weekly report, saved to system/coach_reports
"""
import uuid
from datetime import datetime, timezone

import account
import ai
import risk
import scanner
from store import get, put

REPORT_SYSTEM = (
    "You are the Coach for Iron Paw, a paper-trading account for ASX shares (pretend money, no real orders). One scanner "
    "drafts trades from one rule chosen by the Strategy Lab, a risk check sizes and vetoes them, and the owner approves or "
    "rejects each one by hand. You get the account's statistics worked out in Python, the active rule, the risk settings, "
    "how the owner handled recent signals, the latest backtest of the active rule and the Strategy Lab's results. Write a "
    "short weekly report in plain English, using proper trading terms with a plain explanation in brackets, for example "
    "'drawdown (the biggest fall from a high)'. Compare against Buy and Hold VAS. Say what is working and what isn't, then "
    "suggest up to 3 small changes, each either to the rule or to the risk settings, each with why. Only use numbers that "
    "appear in the data: never invent, estimate or round numbers into new ones. With fewer than 20 closed trades the "
    "evidence is thin, so say so. If there is too little data, say that and suggest nothing. Trust the unseen test period "
    "over practice. changes_already_made lists changes already approved: don't suggest those again.")
REPORT_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["summary", "working", "not_working", "suggestions"],
    "properties": {
        "summary": {"type": "string"},
        "working": {"type": "array", "items": {"type": "string"}},
        "not_working": {"type": "array", "items": {"type": "string"}},
        "suggestions": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["area", "change", "why", "confidence"],
            "properties": {"area": {"type": "string", "enum": ["rule", "risk settings"]}, "change": {"type": "string"},
                           "why": {"type": "string"}, "confidence": {"type": "string", "enum": ["low", "medium", "high"]}}}}}}


def account_stats(a):
    st = account.stats(a)
    v = account.value(a)
    hist = a.get("history", [])
    b = hist[-1]["b"] if hist and hist[-1].get("b") else None
    return {**st, "value": round(v, 2), "return_pct": round(account.pct(v), 2), "cash": round(a["cash"], 2),
            "buy_and_hold_vas_value": b, "buy_and_hold_vas_return_pct": round(account.pct(b), 2) if b else None,
            "open_positions": [{"ticker": p["ticker"], "shares": p["shares"], "entry": round(p["entry"], 3), "now": p.get("mark"),
                                "stop": p["stop"]} for p in a["positions"]],
            "started": a.get("start")}


def signal_stats(recs):
    out = {}
    for r in recs:
        out[r["status"]] = out.get(r["status"], 0) + 1
    return out


def backtest_brief():
    bt = get("system", "backtest_results", None)
    if not bt or "result" not in bt:
        return None
    r = bt["result"]
    return {"run": bt.get("run"), "rule": bt.get("plain"), "verdict": bt.get("verdict"), "buy_and_hold_vas": bt.get("buy_and_hold"),
            "practice": r["practice"], "test": r["test"], "luck_bar_test_pct": bt.get("luck_bar_test_pct")}


def lab_brief():
    lab = get("system", "lab_results", None)
    m = (lab or {}).get("markets", {}).get("stocks", {}).get("fees", {}).get("commsec")
    if not m:
        return None
    return {"run": lab.get("run"), "verdict": m.get("verdict"), "counts": m.get("counts"), "buy_and_hold": m.get("buy_and_hold"),
            "survivors": [{"plain": s["plain"], "test": s["test"], "practice_return_pct": s["practice"]["return_pct"]}
                          for s in m.get("survivors", [])[:5]]}


def changes_made(reports):
    done = [{"change": s["change"], "area": s.get("area") or f"{s.get('bot')} ({s.get('race')})", "approved_in_report": r.get("time", "")[:10]}
            for r in reports for s in r.get("suggestions", []) if s.get("status") == "approved"]
    return done[::-1][:12]


def run_report(now):
    a = get("system", account.DOC, None)
    if not a:
        print("No paper account yet, no report.")
        return None
    recs = (get("system", "recommendations", None) or {}).get("items", [])
    rule = get("system", "active_rule", None) or scanner.DEFAULT_RULE
    reports = get("system", "coach_reports", None) or []
    stats = account_stats(a)
    payload = {"account": stats, "signals": signal_stats(recs), "active_rule": {**rule, "plain": scanner.plain(rule)},
               "risk_settings": risk.settings(get("system", "settings", None)), "backtest": backtest_brief(),
               "strategy_lab": lab_brief(), "changes_already_made": changes_made(reports)}
    report = {"id": uuid.uuid4().hex[:8], "time": now.isoformat(), "stats": stats}
    try:
        data = ai.coach_json(REPORT_SYSTEM, payload, REPORT_SCHEMA)
    except Exception as e:
        report.update(summary=f"The Coach couldn't reach the AI this week ({type(e).__name__}), so there is no written report. The stats are saved.",
                      working=[], not_working=[], suggestions=[], ai_error=str(e)[:300])
    else:
        n = stats["closed"]  # the real count, not the model's
        report.update(summary=data["summary"].strip(), working=data["working"], not_working=data["not_working"],
                      suggestions=[{**s, "id": uuid.uuid4().hex[:8], "trades": n, "confidence": "low" if n < 20 else s["confidence"],
                                    "status": "new"} for s in data["suggestions"][:3]])
    reports.append(report)
    put("system", "coach_reports", reports[-30:])
    print(report["summary"])
    return report


if __name__ == "__main__":
    run_report(datetime.now(timezone.utc))
