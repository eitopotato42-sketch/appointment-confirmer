"""Tests for the web page's server, using the same scripted stand-in for the AI."""
import tempfile
import unittest
from pathlib import Path

import anthropic
import httpx

from confirmer.conversation import MAX_CLIENT_TURNS
from confirmer.rules import add_do_not_call, load_do_not_call, normalise_phone
from confirmer.web import create_app
from tests.test_confirmer import OTHER, PERSON, FakeAI, at, reply

REAL_PERSON = "021 555 0199"  # stands in for an opt-out that isn't one of the made-up clients


class WebTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.list_file = self.folder / "do_not_call.json"
        self.data = {"business": "Test Salon", "appointments": [PERSON, OTHER]}

    def client(self, ai, clock=lambda: at(10)):
        self.ai = ai
        return create_app(ai, self.data, self.folder, clock).test_client()

    def start(self, web, number=0, **extra):
        response = web.post("/api/calls", json={"client": number, **extra})
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def test_page_loads_without_secrets(self):
        web = self.client(FakeAI())
        for path in ("/", "/static/app.js", "/static/style.css"):
            with self.subTest(path=path):
                response = web.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn(b"sk-ant", response.data)
                self.assertNotIn(b"api.anthropic.com", response.data)
                response.close()

    def test_lists_the_clients(self):
        add_do_not_call(self.list_file, OTHER["phone"])
        clients = self.client(FakeAI()).get("/api/clients").get_json()
        self.assertEqual(clients["business"], "Test Salon")
        self.assertEqual([c["client"] for c in clients["clients"]], ["Aroha Test", "Ben Example"])
        self.assertEqual([c["do_not_call"] for c in clients["clients"]], [False, True])

    def test_a_whole_call(self):
        web = self.client(FakeAI(reply("Can you make it?"), reply("Great, bye!", "confirmed", "Coming.")))
        call = self.start(web)
        self.assertIn("AI assistant", call["say"][0])
        self.assertEqual(self.ai.requests, 0)  # the opening line is fixed text

        first = web.post(f"/api/calls/{call['id']}/reply", json={"text": "yes"}).get_json()
        self.assertEqual((first["say"], first["finished"]), (["Can you make it?"], False))

        last = web.post(f"/api/calls/{call['id']}/reply", json={"text": "I'll be there"}).get_json()
        self.assertEqual((last["result"], last["note"]), ("confirmed", "Coming."))
        self.assertIn("**Client:** I'll be there", last["report"])
        saved = next((self.folder / "reports").iterdir()).read_text()
        self.assertEqual(saved, last["report"])

        # The finished call is gone.
        again = web.post(f"/api/calls/{call['id']}/reply", json={"text": "hello?"})
        self.assertEqual(again.status_code, 404)

    def test_hang_up(self):
        web = self.client(FakeAI())
        call = self.start(web)
        ended = web.post(f"/api/calls/{call['id']}/hangup").get_json()
        self.assertEqual(ended["result"], "unclear")
        self.assertIn("hung up", ended["note"])
        self.assertEqual(self.ai.requests, 0)

    def test_decline_uses_no_ai_and_saves_nothing(self):
        web = self.client(FakeAI())
        call = self.start(web)
        self.assertEqual(web.post(f"/api/calls/{call['id']}/decline").get_json(), {"declined": True})
        self.assertEqual(self.ai.requests, 0)
        self.assertFalse((self.folder / "reports").exists())
        # The declined call can't be carried on afterwards.
        again = web.post(f"/api/calls/{call['id']}/reply", json={"text": "hello?"})
        self.assertEqual(again.status_code, 404)
        self.assertEqual(web.post(f"/api/calls/{call['id']}/decline").status_code, 404)

    def test_cannot_decline_after_answering(self):
        web = self.client(FakeAI(reply("Can you make it?")))
        call = self.start(web)
        web.post(f"/api/calls/{call['id']}/reply", json={"text": "yes"})
        self.assertEqual(web.post(f"/api/calls/{call['id']}/decline").status_code, 409)

    def test_do_not_call_is_saved_and_blocks(self):
        web = self.client(FakeAI(reply("Understood, bye.", "do not call")))
        call = self.start(web)
        web.post(f"/api/calls/{call['id']}/reply", json={"text": "stop calling me"})
        self.assertIn(normalise_phone(PERSON["phone"]), load_do_not_call(self.list_file))
        self.assertEqual(self.start(web), {"skipped": "On the do-not-call list"})

    def test_calling_hours_and_pretend_ten_am(self):
        web = self.client(FakeAI(), clock=lambda: at(20))
        self.assertIn("Outside calling hours", self.start(web)["skipped"])
        call = self.start(web, pretend_10am=True)
        self.assertIn("id", call)

    def test_reset_clears_only_made_up_clients(self):
        for phone in (PERSON["phone"], OTHER["phone"], REAL_PERSON):
            add_do_not_call(self.list_file, phone)
        web = self.client(FakeAI())
        self.assertEqual(web.post("/api/reset").get_json(), {"removed": 2})
        self.assertEqual(load_do_not_call(self.list_file), {normalise_phone(REAL_PERSON)})
        self.assertEqual(web.post("/api/reset").get_json(), {"removed": 0})

    def test_reset_with_no_list_is_fine(self):
        web = self.client(FakeAI())
        self.assertEqual(web.post("/api/reset").get_json(), {"removed": 0})
        self.assertFalse(self.list_file.exists())

    def test_bad_requests_are_refused(self):
        web = self.client(FakeAI())
        for body in ({}, {"client": 99}, {"client": -1}, {"client": "0"}, {"client": True}):
            with self.subTest(body=body):
                self.assertEqual(web.post("/api/calls", json=body).status_code, 400)
        call = self.start(web)
        path = f"/api/calls/{call['id']}/reply"
        self.assertEqual(web.post(path, json={}).status_code, 400)
        self.assertEqual(web.post(path, json={"text": "x" * 501}).status_code, 400)
        self.assertEqual(web.post("/api/calls/made-up/reply", json={"text": "hi"}).status_code, 404)
        self.assertEqual(self.ai.requests, 0)

    def test_sign_in_problem_is_explained(self):
        failure = anthropic.AuthenticationError(
            "bad key", response=_response(401), body=None
        )
        web = self.client(FakeAI(failure))
        call = self.start(web)
        response = web.post(f"/api/calls/{call['id']}/reply", json={"text": "yes"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("ant auth login", response.get_json()["error"])

    def test_endless_call_is_stopped(self):
        web = self.client(FakeAI(*[reply("Sorry?")] * MAX_CLIENT_TURNS))
        call = self.start(web)
        for _ in range(MAX_CLIENT_TURNS):
            answer = web.post(f"/api/calls/{call['id']}/reply", json={"text": "hmm"}).get_json()
        self.assertTrue(answer["finished"])
        self.assertEqual(answer["result"], "unclear")
        self.assertEqual(len(answer["say"]), 2)  # the AI's reply, then the goodbye


def _response(status):
    return httpx.Response(status, request=httpx.Request("POST", "https://example.invalid"))


if __name__ == "__main__":
    unittest.main()
