"""Who you actually write to. Anyone you've emailed in the last 2 years counts as a real contact.

Stored in Supabase as hashes (sha256 of the lower-case address), not readable addresses.
Refreshed at most once a week, so it costs a few hundred cheap API calls weekly.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from email.utils import getaddresses

from .gmail_service import GmailService

OWNER = "Ty"
DOC = "gmail_contacts"
REFRESH_DAYS = 7


def address_hash(address: str) -> str:
    return hashlib.sha256(address.strip().lower().encode("utf-8")).hexdigest()


def hashes_from_headers(values: list[str]) -> set[str]:
    return {address_hash(addr) for _, addr in getaddresses(values) if "@" in addr}


def is_contact(contacts: set[str], address: str) -> bool:
    return bool(address) and address_hash(address) in contacts


def load_contacts(store, service: GmailService | None = None, now: datetime | None = None,
                  force: bool = False) -> set[str]:
    """Cached hashes; rebuilt from Sent mail when older than a week (if a service is given)."""
    now = now or datetime.now(timezone.utc)
    data = {}
    try:
        data = store.get(OWNER, DOC, {}) or {}
    except Exception:
        data = {}
    cached = set(data.get("hashes", []))
    try:
        fresh = now - datetime.fromisoformat(data["updated"]) < timedelta(days=REFRESH_DAYS)
    except (KeyError, ValueError, TypeError):
        fresh = False
    if service is None or (fresh and not force):
        return cached
    hashes = hashes_from_headers(service.sent_recipients())
    try:
        store.put(OWNER, DOC, {"hashes": sorted(hashes), "updated": now.isoformat()})
    except Exception:
        pass  # a missing cache only costs a rebuild next time
    return hashes
