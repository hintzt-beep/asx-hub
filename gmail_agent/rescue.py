"""Spam rescue: Gmail deletes Spam for good after 30 days, so an important email filtered there by
mistake can quietly disappear. This checks recent Spam and moves genuine important mail back.

Strict on purpose (scammers fake banks), an email is rescued only if:
- it's from a protected sender's real domain (bank, bill, work, security) AND the sender passed
  Gmail's DMARC check (proves the domain is real), or
- it's from someone you've emailed before, not a mailing list, AND passed DMARC or DKIM.
Each rescued email goes back to the Inbox with the label "Agent/Rescued from spam". Logged and undoable.
An email you put back in Spam yourself is never rescued again.
"""
from __future__ import annotations

from dataclasses import dataclass

from .audit import AuditLog
from .classifier import auth_results, classify, sender_parts
from .contacts import is_contact
from .gmail_service import GmailService, MessageMeta
from .report import LABEL_PREFIX

RESCUE_LABEL = LABEL_PREFIX + "Rescued from spam"
SPAM_QUERY = "in:spam newer_than:7d"


@dataclass
class RescueResult:
    checked: int = 0
    rescued: int = 0
    dry_run: bool = True

    def text(self) -> str:
        verb = "would rescue" if self.dry_run else "rescued"
        return f"Spam check: {self.checked} recent spam emails checked, {verb} {self.rescued} genuine ones."


def should_rescue(meta: MessageMeta, contacts: set[str]) -> tuple[bool, str]:
    if "SPAM" not in meta.labels:
        return False, ""
    c = classify(meta)
    auth = auth_results(meta.headers.get("authentication-results", ""))
    if c.protected and auth.get("dmarc") == "pass":
        return True, f"{c.category} sender passed DMARC"
    if ("list-unsubscribe" not in meta.headers and is_contact(contacts, sender_parts(meta.sender)[1])
            and "pass" in (auth.get("dmarc"), auth.get("dkim"))):
        return True, "someone you've emailed before, sender verified"
    return False, ""


def rescued_before(audit: AuditLog) -> set[str]:
    return {e["message_id"] for e in audit.entries if e.get("kind") == "rescue" and e.get("status") == "applied"}


def rescue_spam(service: GmailService, audit: AuditLog, contacts: set[str], dry_run: bool,
                run_id: str, limit: int = 100) -> RescueResult:
    spam = service.recent(SPAM_QUERY, limit, include_spam=True)
    result = RescueResult(checked=len(spam), dry_run=dry_run)
    skip = rescued_before(audit)
    picks = []
    for m in spam:
        ok, why = should_rescue(m, contacts)
        if ok and m.id not in skip:
            picks.append((m.id, why))
    result.rescued = len(picks)
    if dry_run or not picks:
        return result

    for m_id, why in picks:
        audit.add(run_id, m_id, "rescue", RESCUE_LABEL, "proposed", why)
    audit.save()  # log first; if this fails nothing in Gmail changes
    labels = service.list_labels()
    for name in (LABEL_PREFIX.rstrip("/"), RESCUE_LABEL):
        if name not in labels:
            labels[name] = service.create_label(name)
    service.modify_labels([m for m, _ in picks], add=["INBOX", labels[RESCUE_LABEL]], remove=["SPAM"])
    for m_id, why in picks:
        audit.add(run_id, m_id, "rescue", RESCUE_LABEL, "applied", why)
    audit.save()
    return result
