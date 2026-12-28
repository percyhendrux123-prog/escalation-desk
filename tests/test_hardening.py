"""What the desk does when a part of it breaks, and ways round the gate."""
import os
import sqlite3
import stat

from escalation_desk import Action, Desk, JsonlChannel, JsonlSource, Resolution, Store
from tests.test_desk import DeskBase, ok_handler, read, write


class Down:
    def send(self, thread, text):
        raise OSError("channel down")


class HardeningTest(DeskBase):
    def ticket(self):
        write(self.inbox, [self.msg(1, "Axiom, help")])
        self.desk.watch_once()

    def status(self, tid):
        return self.desk.store.ticket(tid)["status"]

    def kinds(self):
        return [e["kind"] for e in self.desk.store.events()]

    def test_reply_the_channel_refused_is_not_called_done(self):
        self.ticket()
        self.desk.channel = Down()
        tid = self.desk.work_once(ok_handler, worker="w")
        self.assertEqual(self.status(tid), "needs_human")
        self.assertIn("send_failed", self.kinds())

    def test_reply_lost_in_a_crash_is_not_called_done(self):
        self.ticket()
        # An earlier worker reserved the reply, then died before the channel took it.
        self.desk.store.claim("w1", lease_s=-1)
        self.desk.store.record_send("reply:1", "t1", "fixed")
        tid = self.desk.work_once(ok_handler, worker="w2")
        self.assertEqual(self.status(tid), "needs_human")
        self.assertNotIn("fixed", [m["text"] for m in read(self.outbox)])

    def test_failed_holding_line_is_logged_and_later_messages_still_open(self):
        self.desk.channel = Down()
        write(self.inbox, [self.msg(1, "Axiom, help"), self.msg(2, "Axiom, me too")])
        self.assertEqual(len(self.desk.watch_once()), 2)
        self.assertEqual(self.kinds().count("send_failed"), 2)

    def test_worker_that_lost_its_lease_cannot_reply_or_close(self):
        self.ticket()

        def slow(t):
            # While this worker is busy its lease runs out and another one sends the ticket to a person.
            self.desk.store.db.execute("UPDATE tickets SET lease_expires=0")
            self.desk.work_once(lambda _t: Resolution("x", "x", actions=[Action("refund")]), worker="w2")
            return ok_handler(t)

        tid = self.desk.work_once(slow, worker="w1")
        self.assertEqual(self.status(tid), "needs_human")
        self.assertEqual(len(read(self.outbox)), 1)  # the holding line only

    def test_reply_is_reviewed_even_when_the_handler_does_not_list_it(self):
        self.ticket()
        self.desk.policy = {"reply_in_thread": "human"}
        tid = self.desk.work_once(lambda t: Resolution("hello", "x"), worker="w")
        self.assertEqual(self.status(tid), "needs_human")
        self.assertEqual(len(read(self.outbox)), 1)

    def test_handler_that_returns_nonsense_sends_nothing(self):
        self.ticket()
        for bad in (None, "done", Resolution("x", "x", actions=[Action(["refund"])])):
            self.desk.store.db.execute("UPDATE tickets SET lease_expires=0, status='claimed', attempts=0")
            self.desk.work_once(lambda t, bad=bad: bad, worker="w")
        self.assertEqual(len(read(self.outbox)), 1)
        self.assertEqual(self.kinds().count("handler_error"), 3)

    def test_bad_line_does_not_hide_the_next_message(self):
        with open(self.inbox, "w") as f:
            f.write('not json\n{"id": "x", "thread": "t", "sender": "c", "text": "Axiom, a"}\n')
        write(self.inbox, [self.msg(3, "Axiom, help")])
        self.assertEqual(len(self.desk.watch_once()), 1)
        self.assertIn("unreadable_messages", self.kinds())

    def test_half_written_last_line_waits_for_the_next_pass(self):
        write(self.inbox, [self.msg(1, "Axiom, one")])
        whole = '{"id": "2", "thread": "t1", "sender": "c", "text": "Axiom, two"}\n'
        with open(self.inbox, "a") as f:
            f.write(whole[:20])
        self.assertEqual(len(self.desk.watch_once()), 1)
        with open(self.inbox, "a") as f:
            f.write(whole[20:])
        self.assertEqual(len(self.desk.watch_once()), 1)

    def test_nothing_is_sent_when_the_store_cannot_be_written(self):
        write(self.inbox, [self.msg(1, "Axiom, help")])
        self.desk.store.db.execute("PRAGMA query_only=ON")  # stands in for a full disk
        with self.assertRaises(sqlite3.OperationalError):
            self.desk.watch_once()
        self.assertEqual(read(self.outbox), [])

    def test_database_is_owner_only(self):
        self.assertEqual(stat.S_IMODE(os.stat(self.db).st_mode), 0o600)

    def test_every_consequential_kind_named_in_the_readme_is_held(self):
        for i, kind in enumerate(["send_payment", "refund", "new_price", "delete_data", "contact_stranger",
                                  "deploy_production", "Refund", "", "reply_in_thread "], 1):
            write(self.inbox, [self.msg(i, "Axiom, go")])
            self.desk.watch_once()
            tid = self.desk.work_once(lambda t, k=kind: Resolution("x", "x", actions=[Action(k)]), worker="w")
            self.assertEqual(self.status(tid), "needs_human", kind)

    def test_late_close_from_an_old_claim_changes_nothing(self):
        self.ticket()
        store = self.desk.store
        old = store.claim("w1", lease_s=-1)
        new = store.claim("w2")
        self.assertTrue(store.finish(new["id"], "needs_human", "held", {}, new["attempts"]))
        self.assertFalse(store.finish(old["id"], "done", "ok", {}, old["attempts"]))
        self.assertEqual(self.status(old["id"]), "needs_human")

    def test_every_state_change_is_an_event(self):
        self.ticket()
        self.desk.work_once(ok_handler, worker="w")
        self.assertEqual(self.kinds(), ["opened", "holding_sent", "claimed", "done"])
