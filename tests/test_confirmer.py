"""These tests use a scripted stand-in for the AI: no network, no cost."""
import contextlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import anthropic

from confirmer.__main__ import run
from confirmer.conversation import MAX_CLIENT_TURNS, run_call
from confirmer.rules import (
    AUCKLAND, add_do_not_call, load_do_not_call, normalise_phone, reason_to_skip,
)

PERSON = {"client": "Aroha Test", "phone": "020 0000 0001", "service": "Haircut", "time": "9:30am"}
OTHER = {"client": "Ben Example", "phone": "020 0000 0002", "service": "Colour", "time": "11am"}


def at(hour, minute=0):
    return datetime(2026, 12, 22, hour, minute, tzinfo=AUCKLAND)


def reply(say, result="in progress", note="", stop_reason="end_turn"):
    text = json.dumps({"say": say, "result": result, "note": note})
    return SimpleNamespace(
        stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)]
    )


class FakeAI:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = 0
        self.beta = SimpleNamespace(messages=self)

    def create(self, **_):
        self.requests += 1
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def typed(*lines):
    lines = iter(lines)
    return lambda: next(lines, None)


class RuleTests(unittest.TestCase):
    def test_calling_hours_edges(self):
        for moment, allowed in [
            (at(8, 59), False), (at(9), True), (at(17, 59), True), (at(18), False),
        ]:
            with self.subTest(moment=moment):
                self.assertEqual(reason_to_skip(PERSON["phone"], moment, set()) is None, allowed)

    def test_hours_use_auckland_time(self):
        ten_am_in_auckland = datetime(2026, 12, 21, 21, 0, tzinfo=timezone.utc)
        self.assertIsNone(reason_to_skip(PERSON["phone"], ten_am_in_auckland, set()))

    def test_phone_formats_match(self):
        forms = ["020 0000 0001", "+64 20 0000 0001", "0064-20-0000-0001", "+64 (0)20 0000 0001"]
        self.assertEqual(len({normalise_phone(f) for f in forms}), 1)
        with self.assertRaises(ValueError):
            normalise_phone("unknown")

    def test_do_not_call_is_saved_and_blocks(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "list.json"
            self.assertEqual(load_do_not_call(path), set())
            add_do_not_call(path, "020 0000 0001")
            add_do_not_call(path, "020 0000 0002")
            saved = load_do_not_call(path)
            self.assertEqual(len(saved), 2)
            self.assertIn("do-not-call", reason_to_skip("+64 20 0000 0001", at(10), saved))

    def test_damaged_list_is_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "list.json"
            path.write_text("[oops")
            with self.assertRaises(ValueError):
                load_do_not_call(path)


class ConversationTests(unittest.TestCase):
    def call(self, ai, listen):
        return run_call(ai, "Test Salon", PERSON, "Wednesday", listen, lambda _: None)

    def test_opening_says_ai_and_hides_the_appointment(self):
        call = self.call(FakeAI(), typed())
        opening = call.transcript[0][1]
        self.assertIn("AI assistant", opening)
        for private in ("Haircut", "9:30am", "Wednesday"):
            self.assertNotIn(private, opening)
        self.assertEqual(call.result, "unclear")  # hung up

    def test_call_ends_when_there_is_a_result(self):
        ai = FakeAI(reply("Can you make it?"), reply("Great, bye!", "confirmed", "Coming."))
        call = self.call(ai, typed("yes", "I'll be there", "never heard"))
        self.assertEqual((call.result, call.note), ("confirmed", "Coming."))
        self.assertEqual(len(call.transcript), 5)

    def test_problems_become_unclear(self):
        for bad in [
            reply("Bye", "confirmed", stop_reason="max_tokens"),
            reply("Bye", "confirmed", stop_reason="refusal"),
            reply("Bye", "made-up result"),
            anthropic.APIConnectionError(request=None),
        ]:
            with self.subTest(bad=bad):
                self.assertEqual(self.call(FakeAI(bad), typed("yes")).result, "unclear")

    def test_endless_call_is_stopped(self):
        ai = FakeAI(*[reply("Sorry?")] * (MAX_CLIENT_TURNS + 5))
        self.assertEqual(self.call(ai, lambda: "hmm").result, "unclear")
        self.assertEqual(ai.requests, MAX_CLIENT_TURNS)


class WholeRunTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.data = {"business": "Test Salon", "appointments": [PERSON, OTHER]}

    def go(self, ai, listen, clock=lambda: at(10)):
        with contextlib.redirect_stdout(io.StringIO()):
            return run(ai, self.data, clock, self.folder, listen).read_text()

    def test_stop_calling_me_blocks_the_next_run(self):
        self.go(
            FakeAI(reply("Understood, bye.", "do not call"), reply("Bye!", "confirmed")),
            typed("stop calling me", "yes"),
        )
        second = FakeAI(reply("Bye!", "confirmed"))
        report = self.go(second, typed("yes"))
        self.assertEqual(second.requests, 1)  # only Ben
        self.assertIn("Skipped: On the do-not-call list", report)

    def test_no_calls_after_hours(self):
        ai = FakeAI()
        report = self.go(ai, typed(), clock=lambda: at(20))
        self.assertEqual(ai.requests, 0)
        self.assertEqual(report.count("Skipped: Outside calling hours"), 2)

    def test_hours_are_rechecked_during_a_run(self):
        times = iter([at(17, 58), at(17, 59), at(18, 1)])
        report = self.go(
            FakeAI(reply("Bye!", "confirmed")), typed("yes"), clock=lambda: next(times)
        )
        self.assertIn("Aroha Test**, 9:30am, Haircut: confirmed", report)
        self.assertIn("Ben Example**, 11am, Colour: skipped", report)

    def test_report_survives_stopping_early(self):
        def listen_then_stop(answers=iter(["yes"])):
            try:
                return next(answers)
            except StopIteration:
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.go(FakeAI(reply("Bye!", "confirmed")), listen_then_stop)
        saved = next((self.folder / "reports").iterdir()).read_text()
        self.assertIn("confirmed", saved)


if __name__ == "__main__":
    unittest.main()
