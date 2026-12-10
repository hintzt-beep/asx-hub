"""Daily phone summary through ntfy (the same app as the Iron Paw alerts).

What it says: what's important since yesterday, what needs action or a reply, anything rescued
from Spam, and how much routine mail arrived. Sent every day, even a quiet one, so you know the
agent is alive. If the agent can't log in to Gmail, this is where you hear about it.

Privacy: GMAIL_DIGEST_DETAIL=full (default) shows sender name and a shortened subject for important
emails; =counts shows numbers only. Never email bodies. Topic: NTFY_TOPIC_TY.
"""
from __future__ import annotations

import os
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.utils import parseaddr

from .audit import AuditLog
from .classifier import classify
from .gmail_service import MessageMeta
from .important import importance

GMAIL_IMPORTANT_URL = "https://mail.google.com/mail/u/0/#label/Agent%2FImportant"
MAX_LISTED = 8


def push(title: str, body: str, tags: str = "email", priority: str = "default", click: str = GMAIL_IMPORTANT_URL) -> bool:
    topic = os.environ.get("NTFY_TOPIC_TY", "")
    if not topic:
        print("No ntfy topic set (NTFY_TOPIC_TY): summary not sent.")
        return False
    headers = {"Title": title, "Tags": tags, "Priority": priority, "Click": click,
               "Actions": f"view, Open Gmail, {click}"}
    try:
        req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=body.encode("utf-8"), headers=headers)
        urllib.request.urlopen(req, timeout=15)
        return True
    except Exception as exc:  # a failed push never breaks a run
        print(f"Summary push failed ({type(exc).__name__}).")
        return False


def _short(text: str, n: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def sender_name(from_header: str) -> str:
    name, addr = parseaddr(from_header or "")
    return name or addr.split("@")[0] or "unknown"


def build_digest(messages: list[MessageMeta], contacts: set[str], audit: AuditLog | None = None,
                 detail: str = "full", dry_run: bool = False, now: datetime | None = None) -> tuple[str, str, str]:
    """(title, body, priority) for the daily summary."""
    now = now or datetime.now(timezone.utc)
    important, cats = [], Counter()
    action = reply = 0
    for m in messages:
        c = classify(m)
        cats[c.category] += 1
        imp, why = importance(m, c, contacts)
        action += c.urgent
        reply += c.needs_reply
        if imp:
            important.append((m, c, why))
    since = now - timedelta(days=1)
    rescued = 0
    for e in (audit.entries if audit else []):
        try:
            recent = datetime.fromisoformat(e["at"].replace("Z", "+00:00")) >= since
        except (KeyError, ValueError):
            recent = False
        rescued += recent and e.get("kind") == "rescue" and e.get("status") == "applied"

    lines: list[str] = []
    if important:
        lines.append(f"Important ({len(important)}):")
        if detail == "full":
            # urgent first, then needs reply, then the rest
            important.sort(key=lambda x: (not x[1].urgent, not x[1].needs_reply))
            for m, c, why in important[:MAX_LISTED]:
                flag = "⚠ " if c.urgent else ("↩ " if c.needs_reply else "")
                lines.append(f"• {flag}{_short(sender_name(m.sender), 24)}: {_short(m.subject, 60)}")
            if len(important) > MAX_LISTED:
                lines.append(f"  …and {len(important) - MAX_LISTED} more (Agent/Important)")
    else:
        lines.append("Nothing important since yesterday.")
    lines.append(f"Needs action: {action} · Needs reply: {reply}")
    if rescued:
        lines.append(f"🛟 Rescued from Spam: {rescued} (label Agent/Rescued from spam)")
    routine = cats["Newsletters and marketing"] + cats["Notifications and automated"]
    lines.append(f"Also arrived: {len(messages)} emails, {routine} newsletters/notifications")
    if dry_run:
        lines.append("Dry run: labels and rescues are switched off (repo variable GMAIL_DRY_RUN).")

    title = f"Gmail: {len(important)} important" + (f", {rescued} rescued from Spam" if rescued else "")
    priority = "high" if rescued or action else "default"
    return title, "\n".join(lines), priority
