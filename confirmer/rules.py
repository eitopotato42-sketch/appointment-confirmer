"""Rules checked by ordinary code before every call. The AI cannot override these."""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

AUCKLAND = ZoneInfo("Pacific/Auckland")
OPENS = time(9, 0)
CLOSES = time(18, 0)  # no calls start at or after this time


def normalise_phone(phone: str) -> str:
    """Make '+64 20 123', '0064 20 123' and '020 123' compare as the same number."""
    digits = re.sub(r"\D", "", phone)
    if digits.startswith("0064"):
        digits = digits[4:]
    elif digits.startswith("64"):
        digits = digits[2:]
    digits = digits.lstrip("0")
    if not digits:
        raise ValueError(f"Not a usable phone number: {phone!r}")
    return "+64" + digits


def load_do_not_call(path: Path) -> set[str]:
    """A missing file means nobody has opted out. A damaged file is an error, so
    that we never call someone just because their opt-out could not be read."""
    if not path.exists():
        return set()
    try:
        return {normalise_phone(number) for number in json.loads(path.read_text())}
    except (ValueError, TypeError) as error:
        raise ValueError(f"Cannot read the do-not-call list {path}: {error}") from error


def save_do_not_call(path: Path, numbers: set[str]) -> None:
    # Write a new file, then swap it in, so a crash cannot leave half a list.
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(sorted(numbers), indent=2) + "\n")
    os.replace(temporary, path)


def add_do_not_call(path: Path, phone: str) -> None:
    save_do_not_call(path, load_do_not_call(path) | {normalise_phone(phone)})


def remove_do_not_call(path: Path, phones: list[str]) -> int:
    """Take these numbers off the list. Returns how many were on it."""
    numbers = load_do_not_call(path)
    removing = numbers & {normalise_phone(phone) for phone in phones}
    if removing:
        save_do_not_call(path, numbers - removing)
    return len(removing)


def reason_to_skip(phone: str, now: datetime, do_not_call: set[str]) -> str | None:
    """Return why this call must not happen, or None if it is allowed."""
    if normalise_phone(phone) in do_not_call:
        return "On the do-not-call list"
    if not OPENS <= now.astimezone(AUCKLAND).time() < CLOSES:
        return "Outside calling hours (9am to 6pm, Auckland time)"
    return None
