"""Run the simulation: python -m confirmer"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import anthropic

from .conversation import run_call
from .report import build_report, save_report
from .rules import AUCKLAND, add_do_not_call, load_do_not_call, reason_to_skip

PROJECT = Path(__file__).resolve().parent.parent
SIGN_IN_HELP = (
    "Could not sign in to the Claude API. Run `ant auth login`, or set ANTHROPIC_API_KEY."
)


def listen() -> str | None:
    try:
        words = input("You: ")
    except EOFError:
        print()
        return None
    return None if words.strip().lower() == "/hangup" else words


def run(api, data: dict, clock, folder: Path, listen=listen) -> Path:
    """Work through the list. The report is saved even if the run stops early."""
    started = clock()
    tomorrow = started + timedelta(days=1)
    day = f"{tomorrow:%A} {tomorrow.day} {tomorrow:%B}"
    do_not_call_file = folder / "do_not_call.json"
    entries: list[dict] = []
    try:
        for appointment in data["appointments"]:
            print(f"\n--- {appointment['client']} ---")
            # Checked afresh each time: the clock and the list can change during a run.
            skipped = reason_to_skip(
                appointment["phone"], clock(), load_do_not_call(do_not_call_file)
            )
            if skipped:
                print(f"Skipped: {skipped}")
                entries.append({"appointment": appointment, "skipped": skipped})
                continue
            call = run_call(
                api, data["business"], appointment, day, listen, lambda t: print(f"AI:  {t}")
            )
            entries.append({"appointment": appointment, "call": call})
            if call.result == "do not call":
                add_do_not_call(do_not_call_file, appointment["phone"])
            print(f"[Result: {call.result}]")
    finally:
        text = build_report(data["business"], day, started, entries)
        path = save_report(folder / "reports", text, started)
        print(f"\nReport saved to {path}")
    return path


def auckland_time(text: str) -> datetime:
    moment = datetime.fromisoformat(text)
    return moment.astimezone(AUCKLAND) if moment.tzinfo else moment.replace(tzinfo=AUCKLAND)


def main() -> int:
    parser = argparse.ArgumentParser(prog="confirmer", description=__doc__)
    parser.add_argument("--client", help="only call clients whose name contains this")
    parser.add_argument(
        "--now", type=auckland_time, help="pretend it is this time, e.g. 2026-12-22T10:00"
    )
    options = parser.parse_args()

    data = json.loads((PROJECT / "appointments.json").read_text())
    if options.client:
        wanted = options.client.lower()
        data["appointments"] = [
            a for a in data["appointments"] if wanted in a["client"].lower()
        ]
        if not data["appointments"]:
            parser.error(f"no client matches {options.client!r}")

    api = anthropic.Anthropic()
    print("You are the client. Type your replies, or /hangup to end a call.")
    try:
        run(api, data, lambda: options.now or datetime.now(AUCKLAND), PROJECT)
    except KeyboardInterrupt:
        print("Stopped.")
        return 130
    except anthropic.AuthenticationError:
        print(SIGN_IN_HELP, file=sys.stderr)
        return 1
    except TypeError as error:
        # The SDK raises a plain TypeError when it finds no credentials at all.
        if "authentication method" not in str(error):
            raise
        print(SIGN_IN_HELP, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
