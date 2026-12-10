"""Increment 4 tests: important emails, contacts, spam rescue, daily summary, schedule commands.

Run:  python -m unittest tests.test_important
"""
from __future__ import annotations

import io
import os
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from unittest import mock

from gmail_agent import cli
from gmail_agent.actions import apply_labels, undo_run
from gmail_agent.audit import AuditLog, MemoryStore
from gmail_agent.classifier import classify
from gmail_agent.contacts import DOC, OWNER, address_hash, hashes_from_headers, load_contacts
from gmail_agent.digest import build_digest
from gmail_agent.gmail_service import GmailService, MessageMeta
from gmail_agent.important import importance
from gmail_agent.report import IMPORTANT_LABEL, propose
from gmail_agent.rescue import RESCUE_LABEL, rescue_spam, should_rescue
from tests.fake_gmail import FakeClient, RefreshError, msg

PASS = "mx.google.com; dkim=pass; spf=pass; dmarc=pass"
FAIL = "mx.google.com; dkim=fail; spf=fail; dmarc=fail"
WRITES = {"labels.create", "messages.batchModify"}
JESS = {address_hash("jess@gmail.com")}


def meta(sender, subject="Hello", labels=("INBOX",), auth=PASS, unsubscribe=False, i="1"):
    h = {"from": sender, "subject": subject, "authentication-results": auth}
    if unsubscribe:
        h["list-unsubscribe"] = "<mailto:x@y.com>"
    return MessageMeta(id=i, thread_id="t", labels=frozenset(labels), headers=h)


def imp(m, contacts=frozenset()):
    return importance(m, classify(m), set(contacts))[0]


def names(client, mid):
    by_id = {v: k for k, v in client.labels.items()}
    return {by_id.get(x, x) for x in next(m for m in client.data if m["id"] == mid)["labelIds"]}


class ImportanceTests(unittest.TestCase):
    def test_bank_is_important(self):
        self.assertTrue(imp(meta("CommBank <n@commbank.com.au>", "Your statement")))

    def test_security_alert_is_important(self):
        self.assertTrue(imp(meta("Google <no-reply@accounts.google.com>", "Security alert")))

    def test_urgent_is_important(self):
        self.assertTrue(imp(meta("Council <x@council.nsw.gov.au>", "Final notice: rates overdue")))

    def test_contact_is_important(self):
        self.assertTrue(imp(meta("Jess <jess@gmail.com>", "photos"), JESS))

    def test_stranger_chat_not_important(self):
        self.assertFalse(imp(meta("Bob <bob@gmail.com>", "photos")))

    def test_contact_mailing_list_not_important(self):
        self.assertFalse(imp(meta("Jess <jess@gmail.com>", "weekly digest", unsubscribe=True), JESS))

    def test_starred_is_important(self):
        self.assertTrue(imp(meta("X <x@unknown.biz>", "hi", labels=("INBOX", "STARRED"))))

    def test_gmail_important_marketing_ignored(self):
        m = meta("Shop <d@shop.com>", "Sale", labels=("INBOX", "IMPORTANT", "CATEGORY_PROMOTIONS"), unsubscribe=True)
        self.assertFalse(imp(m))

    def test_newsletter_not_important(self):
        self.assertFalse(imp(meta("Shop <d@shop.com>", "50% off", ("INBOX", "CATEGORY_PROMOTIONS"), unsubscribe=True)))

    def test_phishing_never_important(self):
        self.assertFalse(imp(meta("PayPal <a@paypa1.xyz>", "Account suspended", auth=FAIL), JESS))

    def test_important_label_proposed(self):
        m = meta("AGL <b@agl.com.au>", "Bill")
        c = classify(m)
        ok, why = importance(m, c, set())
        self.assertIn(IMPORTANT_LABEL, [a.value for a in propose(c, ok, why)])


class ContactsTests(unittest.TestCase):
    def test_hashes_not_addresses(self):
        h = hashes_from_headers(['"Jess S" <Jess@Gmail.com>, bob@x.com', "not an address"])
        self.assertEqual(h, {address_hash("jess@gmail.com"), address_hash("bob@x.com")})
        self.assertNotIn("jess", str(h))

    def test_built_from_sent_mail_and_cached(self):
        client = FakeClient([msg(1, labels=("SENT",), to="Jess <jess@gmail.com>"),
                             msg(2, labels=("INBOX",), to="me@x.com")], page_size=10)
        store = MemoryStore()
        svc = GmailService(client)
        self.assertEqual(load_contacts(store, svc), JESS)
        calls = len(client.calls)
        self.assertEqual(load_contacts(store, svc), JESS)  # fresh cache: no Gmail calls
        self.assertEqual(len(client.calls), calls)

    def test_refreshed_after_a_week(self):
        store = MemoryStore()
        store.put(OWNER, DOC, {"hashes": [], "updated": (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()})
        client = FakeClient([msg(1, labels=("SENT",), to="jess@gmail.com")])
        self.assertEqual(load_contacts(store, GmailService(client)), JESS)

    def test_cache_only_without_service(self):
        store = MemoryStore()
        store.put(OWNER, DOC, {"hashes": sorted(JESS), "updated": "2020-01-01T00:00:00+00:00"})
        self.assertEqual(load_contacts(store), JESS)


class RescueRuleTests(unittest.TestCase):
    def test_real_bank_in_spam_rescued(self):
        self.assertTrue(should_rescue(meta("NAB <alerts@nab.com.au>", "Statement", ("SPAM",)), set())[0])

    def test_fake_bank_failing_dmarc_not_rescued(self):
        self.assertFalse(should_rescue(meta("NAB <alerts@nab.com.au>", "Verify", ("SPAM",), auth=FAIL), set())[0])

    def test_lookalike_domain_not_rescued(self):
        self.assertFalse(should_rescue(meta("NAB <alerts@nab-secure.com>", "Verify", ("SPAM",)), set())[0])

    def test_contact_rescued_when_verified(self):
        self.assertTrue(should_rescue(meta("Jess <jess@gmail.com>", "hi", ("SPAM",)), JESS)[0])

    def test_contact_unverified_not_rescued(self):
        self.assertFalse(should_rescue(meta("Jess <jess@gmail.com>", "hi", ("SPAM",), auth=FAIL), JESS)[0])

    def test_stranger_not_rescued(self):
        self.assertFalse(should_rescue(meta("Bob <bob@gmail.com>", "hi", ("SPAM",)), JESS)[0])

    def test_only_spam_is_considered(self):
        self.assertFalse(should_rescue(meta("NAB <alerts@nab.com.au>", "Statement", ("INBOX",)), set())[0])


def spam_box():
    return FakeClient([
        msg(1, labels=("SPAM",), sender="NAB <alerts@nab.com.au>", subject="Statement", auth=PASS),
        msg(2, labels=("SPAM",), sender="NAB <alerts@nab-secure.com>", subject="Verify now", auth=FAIL),
        msg(3, labels=("INBOX",), sender="AGL <b@agl.com.au>", subject="Bill", auth=PASS),
    ], page_size=10)


class RescueActionTests(unittest.TestCase):
    def test_dry_run_changes_nothing(self):
        client, audit = spam_box(), AuditLog(MemoryStore())
        r = rescue_spam(GmailService(client), audit, set(), dry_run=True, run_id="r")
        self.assertEqual((r.checked, r.rescued), (2, 1))
        self.assertFalse(WRITES & set(client.calls))
        self.assertEqual(audit.entries, [])

    def test_rescue_moves_to_inbox_with_label(self):
        client, audit = spam_box(), AuditLog(MemoryStore())
        rescue_spam(GmailService(client), audit, set(), dry_run=False, run_id="r")
        self.assertEqual(names(client, "m1"), {"INBOX", RESCUE_LABEL})
        self.assertIn("SPAM", names(client, "m2"))  # the fake stays in Spam
        self.assertEqual([e["status"] for e in audit.entries if e["kind"] == "rescue"], ["proposed", "applied"])

    def test_not_rescued_again_if_you_put_it_back(self):
        client, audit = spam_box(), AuditLog(MemoryStore())
        rescue_spam(GmailService(client), audit, set(), dry_run=False, run_id="r")
        client.data[0]["labelIds"] = ["SPAM"]  # you moved it back to Spam
        r = rescue_spam(GmailService(client), audit, set(), dry_run=False, run_id="r2")
        self.assertEqual(r.rescued, 0)
        self.assertEqual(names(client, "m1"), {"SPAM"})

    def test_undo_puts_it_back_in_spam(self):
        client, audit = spam_box(), AuditLog(MemoryStore())
        svc = GmailService(client)
        rescue_spam(svc, audit, set(), dry_run=False, run_id="r")
        _, n = undo_run(svc, audit, "r", dry_run=False)
        self.assertEqual(n, 1)
        self.assertEqual(names(client, "m1"), {"SPAM"})

    def test_log_failure_stops_rescue(self):
        class Broken(MemoryStore):
            def put(self, *a):
                raise ConnectionError
        client = spam_box()
        with self.assertRaises(Exception):
            rescue_spam(GmailService(client), AuditLog(Broken()), set(), dry_run=False, run_id="r")
        self.assertFalse(WRITES & set(client.calls))

    def test_apply_never_touches_spam_folder(self):
        client, audit = spam_box(), AuditLog(MemoryStore())
        svc = GmailService(client)
        apply_labels(svc, svc.recent("newer_than:1d", 50), audit, dry_run=False, run_id="r")
        self.assertEqual(names(client, "m1"), {"SPAM"})


class DigestTests(unittest.TestCase):
    def emails(self):
        return [meta("AGL <b@agl.com.au>", "FINAL NOTICE: bill overdue", i="1"),
                meta("Jess Smith <jess@gmail.com>", "Dinner Saturday?", i="2"),
                meta("Shop <d@shop.com>", "Sale", ("INBOX", "CATEGORY_PROMOTIONS"), unsubscribe=True, i="3")]

    def test_full_detail(self):
        title, body, prio = build_digest(self.emails(), JESS)
        self.assertEqual(title, "Gmail: 2 important")
        self.assertIn("AGL: FINAL NOTICE", body)
        self.assertIn("Jess Smith: Dinner Saturday?", body)
        self.assertNotIn("Sale", body)
        self.assertEqual(prio, "high")  # something needs action
        self.assertLess(body.index("AGL"), body.index("Jess"))  # urgent first

    def test_counts_only(self):
        _, body, _ = build_digest(self.emails(), JESS, detail="counts")
        self.assertNotIn("AGL", body)
        self.assertNotIn("Jess", body)
        self.assertIn("Important (2)", body)

    def test_quiet_day(self):
        title, body, prio = build_digest([], set())
        self.assertIn("Nothing important", body)
        self.assertEqual(prio, "default")

    def test_rescues_reported(self):
        audit = AuditLog(MemoryStore())
        audit.add("r", "m9", "rescue", RESCUE_LABEL, "applied")
        title, body, prio = build_digest([], set(), audit)
        self.assertIn("1 rescued", title)
        self.assertEqual(prio, "high")

    def test_old_rescues_not_reported(self):
        audit = AuditLog(MemoryStore())
        audit.entries.append({"at": "2020-01-01T00:00:00Z", "kind": "rescue", "status": "applied", "message_id": "x"})
        self.assertNotIn("rescued", build_digest([], set(), audit)[0])

    def test_dry_run_note(self):
        self.assertIn("Dry run", build_digest([], set(), dry_run=True)[1])

    def test_long_list_is_capped(self):
        many = [meta("AGL <b@agl.com.au>", f"Bill {i}", i=str(i)) for i in range(20)]
        _, body, _ = build_digest(many, set())
        self.assertIn("and 12 more", body)


class ScheduleCliTests(unittest.TestCase):
    def call(self, env, argv, client, store):
        out = io.StringIO()
        pushed = []
        with mock.patch.dict(os.environ, env, clear=True), redirect_stdout(out), \
                mock.patch.object(cli, "build_client", return_value=client), \
                mock.patch.object(cli, "push", side_effect=lambda *a, **k: pushed.append((a, k)) or True):
            code = cli.main(argv, store=store)
        return code, out.getvalue(), pushed

    def test_run_dry_by_default(self):
        client = spam_box()
        code, out, _ = self.call({}, ["run"], client, MemoryStore())
        self.assertEqual(code, 0)
        self.assertIn("DRY RUN", out)
        self.assertIn("would rescue 1", out)
        self.assertFalse(WRITES & set(client.calls))

    def test_run_for_real(self):
        client = spam_box()
        code, out, _ = self.call({"GMAIL_DRY_RUN": "0"}, ["run"], client, MemoryStore())
        self.assertEqual(code, 0)
        self.assertIn("Agent/Important", names(client, "m3"))
        self.assertIn("INBOX", names(client, "m1"))

    def test_run_output_private(self):
        client = spam_box()
        _, out, _ = self.call({"GITHUB_ACTIONS": "true", "GMAIL_DRY_RUN": "0"}, ["run"], client, MemoryStore())
        self.assertNotIn("nab.com.au", out)
        self.assertNotIn("Statement", out)

    def test_digest_sends_and_logs_counts_only(self):
        client = spam_box()
        code, out, pushed = self.call({"GITHUB_ACTIONS": "true"}, ["digest"], client, MemoryStore())
        self.assertEqual(code, 0)
        self.assertEqual(len(pushed), 1)
        self.assertNotIn("AGL", out)  # the log only shows the title with counts
        self.assertFalse(WRITES & set(client.calls))

    def test_digest_warns_phone_when_login_expired(self):
        client = spam_box()
        client.failures = [RefreshError("invalid_grant")]
        code, out, pushed = self.call({}, ["digest"], client, MemoryStore())
        self.assertEqual(code, 1)
        self.assertEqual(pushed[0][0][0], "Gmail agent can't log in")

    def test_run_stays_quiet_when_login_expired(self):
        client = spam_box()
        client.failures = [RefreshError("invalid_grant")]
        code, _, pushed = self.call({}, ["run"], client, MemoryStore())
        self.assertEqual(code, 1)
        self.assertEqual(pushed, [])

    def test_off_switch(self):
        client = spam_box()
        code, out, pushed = self.call({"GMAIL_AGENT_ENABLED": "0"}, ["digest"], client, MemoryStore())
        self.assertIn("switched off", out)
        self.assertEqual((client.calls, pushed), ([], []))


if __name__ == "__main__":
    unittest.main()
