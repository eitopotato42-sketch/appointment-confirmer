"""The web page version: python -m confirmer.web, then open http://127.0.0.1:8000

The page only talks to this server. Only this server talks to Claude, so the API
sign-in never reaches the browser.
"""
from __future__ import annotations

import json
import secrets
import threading
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

import anthropic
from flask import Flask, jsonify, request

from .__main__ import PROJECT, SIGN_IN_HELP
from .conversation import CallSession
from .report import build_report, save_report, tomorrow_label
from .rules import (
    AUCKLAND, add_do_not_call, load_do_not_call, normalise_phone, reason_to_skip,
    remove_do_not_call,
)

HOST = "127.0.0.1"  # only this Mac can open the page
PORT = 8000  # macOS uses 5000 for AirPlay
MAX_REPLY_LENGTH = 500
MAX_OPEN_CALLS = 20  # calls left open in old tabs are dropped, oldest first


def pretend_ten_am(now: datetime) -> datetime:
    return now.astimezone(AUCKLAND).replace(hour=10, minute=0, second=0, microsecond=0)


def create_app(api, data: dict, folder: Path, clock=lambda: datetime.now(AUCKLAND)) -> Flask:
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    do_not_call_file = folder / "do_not_call.json"
    calls: OrderedDict[str, dict] = OrderedDict()
    calls_lock = threading.Lock()
    appointments = data["appointments"]

    def error(message: str, status: int):
        return jsonify({"error": message}), status

    def finish(call_id: str, entry: dict) -> dict:
        """Save the result the same way the terminal version does."""
        with calls_lock:
            calls.pop(call_id, None)
        call = entry["session"].call
        if call.result == "do not call":
            add_do_not_call(do_not_call_file, entry["appointment"]["phone"])
        report = build_report(
            data["business"], entry["day"], entry["started"],
            [{"appointment": entry["appointment"], "call": call}],
        )
        save_report(folder / "reports", report, entry["started"])
        return {"finished": True, "result": call.result, "note": call.note, "report": report}

    def take_turn(call_id: str, action):
        """Run one step of a call, one request at a time per call."""
        with calls_lock:
            entry = calls.get(call_id)
        if entry is None:
            return error("This call has ended or was not found. Go back and pick a client.", 404)
        if not entry["lock"].acquire(blocking=False):
            return error("Still waiting for the last reply.", 409)
        try:
            with calls_lock:
                still_open = calls.get(call_id) is entry
            if not still_open or entry["session"].finished:  # ended or declined just now
                return error("This call has already ended.", 409)
            try:
                said = action(entry["session"])
            except anthropic.AuthenticationError:
                with calls_lock:
                    calls.pop(call_id, None)
                return error(SIGN_IN_HELP, 503)
            except TypeError as problem:
                # The SDK raises a plain TypeError when it finds no credentials at all.
                if "authentication method" not in str(problem):
                    raise
                with calls_lock:
                    calls.pop(call_id, None)
                return error(SIGN_IN_HELP, 503)
            body = {"say": said, "finished": False}
            if entry["session"].finished:
                body.update(finish(call_id, entry))
            return jsonify(body)
        finally:
            entry["lock"].release()

    @app.get("/")
    def page():
        return app.send_static_file("index.html")

    @app.get("/api/clients")
    def clients():
        opted_out = load_do_not_call(do_not_call_file)
        return jsonify({
            "business": data["business"],
            "clients": [
                {
                    "client": a["client"], "phone": a["phone"],
                    "service": a["service"], "time": a["time"],
                    "do_not_call": normalise_phone(a["phone"]) in opted_out,
                }
                for a in appointments
            ],
        })

    @app.post("/api/calls")
    def start_call():
        body = request.get_json(silent=True) or {}
        number = body.get("client")
        if not isinstance(number, int) or isinstance(number, bool) or not (
            0 <= number < len(appointments)
        ):
            return error("Pick a client from the list.", 400)
        appointment = appointments[number]
        started = clock()
        if body.get("pretend_10am") is True:
            started = pretend_ten_am(started)
        skipped = reason_to_skip(
            appointment["phone"], started, load_do_not_call(do_not_call_file)
        )
        if skipped:
            return jsonify({"skipped": skipped})

        day = tomorrow_label(started)
        session = CallSession(api, data["business"], appointment, day)
        call_id = secrets.token_urlsafe(16)
        with calls_lock:
            calls[call_id] = {
                "session": session, "appointment": appointment, "day": day,
                "started": started, "lock": threading.Lock(),
            }
            while len(calls) > MAX_OPEN_CALLS:
                calls.popitem(last=False)
        return jsonify({"id": call_id, "say": [session.opening]})

    @app.post("/api/calls/<call_id>/reply")
    def reply(call_id: str):
        text = (request.get_json(silent=True) or {}).get("text")
        if not isinstance(text, str):
            return error("Type a reply first.", 400)
        if len(text) > MAX_REPLY_LENGTH:
            return error(f"Please keep replies under {MAX_REPLY_LENGTH} characters.", 400)
        return take_turn(call_id, lambda session: session.hear(text))

    @app.post("/api/calls/<call_id>/hangup")
    def hang_up(call_id: str):
        def end(session):
            session.hang_up()
            return []
        return take_turn(call_id, end)

    @app.post("/api/calls/<call_id>/decline")
    def decline(call_id: str):
        """The client didn't answer: forget the call. No AI, no report."""
        with calls_lock:
            entry = calls.get(call_id)
        if entry is None:
            return error("This call has ended or was not found.", 404)
        if not entry["lock"].acquire(blocking=False):
            return error("This call has already been answered.", 409)
        try:
            if entry["session"].client_turns or entry["session"].finished:
                return error("This call has already been answered.", 409)
            with calls_lock:
                calls.pop(call_id, None)
        finally:
            entry["lock"].release()
        return jsonify({"declined": True})

    @app.post("/api/reset")
    def reset():
        removed = remove_do_not_call(do_not_call_file, [a["phone"] for a in appointments])
        return jsonify({"removed": removed})

    return app


def main() -> None:
    data = json.loads((PROJECT / "appointments.json").read_text())
    app = create_app(anthropic.Anthropic(), data, PROJECT)
    print(f"Open http://{HOST}:{PORT} in your browser. Press Ctrl+C to stop.")
    app.run(host=HOST, port=PORT)


if __name__ == "__main__":
    main()
