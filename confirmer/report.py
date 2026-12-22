"""Turns finished and skipped calls into one readable file for the owner."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path


def tomorrow_label(now: datetime) -> str:
    """For example "Wednesday 23 December"."""
    tomorrow = now + timedelta(days=1)
    return f"{tomorrow:%A} {tomorrow.day} {tomorrow:%B}"


def one_line(text: str) -> str:
    return " ".join(text.split())


def build_report(business: str, day: str, now: datetime, entries: list[dict]) -> str:
    """Each entry has an appointment plus either a call or the reason it was skipped."""
    lines = [
        f"# Appointment calls for {business}",
        "",
        f"Simulated calls made {now:%A %d %B %Y, %H:%M} (Auckland time)",
        f"Appointments on {day}",
        "",
        "## Summary",
        "",
    ]
    for entry in entries:
        outcome = entry["call"].result if entry.get("call") else "skipped"
        a = entry["appointment"]
        lines.append(f"- **{a['client']}**, {a['time']}, {a['service']}: {outcome}")
    if not entries:
        lines.append("No calls were made.")

    for entry in entries:
        a, call = entry["appointment"], entry.get("call")
        lines += ["", f"## {a['client']} ({a['phone']})", ""]
        if call is None:
            lines.append(f"Skipped: {entry['skipped']}")
            continue
        lines.append(f"Result: **{call.result}**")
        if call.note:
            lines += ["", f"Note: {one_line(call.note)}"]
        lines += ["", "Transcript:", ""]
        lines += [f"- **{who}:** {one_line(text)}" for who, text in call.transcript]
    return "\n".join(lines) + "\n"


def save_report(folder: Path, text: str, now: datetime) -> Path:
    folder.mkdir(exist_ok=True)
    stem = f"{now:%Y-%m-%d-%H%M%S}"
    number = 1
    while True:
        path = folder / (f"{stem}.md" if number == 1 else f"{stem}-{number}.md")
        try:
            with path.open("x") as file:  # "x" refuses to overwrite an old report
                file.write(text)
            return path
        except FileExistsError:
            number += 1
