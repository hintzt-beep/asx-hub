"""Decides which emails are important. Errs on the side of "important": a false alarm costs a
glance, a missed email could cost much more.

Important if any of:
- from a protected sender: bank/finance, bills, work, security/account alerts
- urgent ("final notice", "action required", ...) or likely needs a reply
- from someone you have emailed before (and not a mailing list)
- you starred it, or Gmail marked it important and it isn't marketing
Never important: likely spam/phishing.
"""
from __future__ import annotations

from .classifier import SPAM, Classification, sender_parts
from .contacts import is_contact
from .gmail_service import MessageMeta

MARKETING = {"Newsletters and marketing", "Notifications and automated"}


def importance(meta: MessageMeta, c: Classification, contacts: set[str]) -> tuple[bool, list[str]]:
    if c.category == SPAM or c.spam_level != "none":
        return False, []
    why: list[str] = []
    mailing_list = "list-unsubscribe" in meta.headers
    if c.protected:
        why.append("protected sender (bank, bill, work or account security)")
    if c.urgent:
        why.append("needs action")
    if c.needs_reply:
        why.append("may need a reply")
    if not mailing_list and is_contact(contacts, sender_parts(meta.sender)[1]):
        why.append("someone you've emailed before")
    if "STARRED" in meta.labels:
        why.append("you starred it")
    if "IMPORTANT" in meta.labels and c.category not in MARKETING and not mailing_list:
        why.append("Gmail marked it important")
    return bool(why), why
