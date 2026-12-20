# Appointment Confirmer

A small AI assistant that phones clients of a local small business to confirm
tomorrow's appointments, then reports back to the owner with a transcript and
a result for each call.

Built in Glendowie, Auckland, as a learning project.

## Goal
Reduce missed appointments for one local business, with clear rules: calls
only at sensible hours, always say it is an AI, and stop calling anyone who
asks not to be contacted.

## Text-only simulation

You type as the client and the AI plays the caller. No real calls are made, and the
clients in `appointments.json` are made up.

Set up once:

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
brew install anthropics/tap/ant
ant auth login   # or set ANTHROPIC_API_KEY
```

Run it:

```
.venv/bin/python -m confirmer                          # everyone on the list
.venv/bin/python -m confirmer --client Aroha           # one client
.venv/bin/python -m confirmer --now 2026-12-22T10:00   # pretend it is 10am
```

Type `/hangup` to end a call. Calls only run from 9am to 6pm Auckland time, so use
`--now` in the evening. Each AI reply uses the Claude API, which costs a small amount.

- `reports/` holds the results and transcripts for the owner.
- `do_not_call.json` holds numbers that asked not to be contacted. To undo a test
  opt-out, remove the number from this file.

Run the tests, which are free and need no sign-in:

```
.venv/bin/python -m unittest
```
