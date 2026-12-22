# Appointment Confirmer

An AI assistant that checks whether clients are coming to tomorrow's appointments, then
gives the business owner a result and a transcript for each call.

It is aimed at small appointment-based businesses in Auckland, such as hair salons, that
lose time to missed appointments.

**Right now it is a text-only simulation.** You type as the client in a terminal, and the
AI plays the caller. It makes no real phone calls. It is a learning project, built in
Glendowie, Auckland.

## How it works

The program goes through a list of appointments one at a time. For each one it checks the
rules, holds the conversation, and records the result. At the end it saves a report.

**Fixed rules, enforced by ordinary code.** The AI cannot change these:

- **Calling hours:** calls only start between 9am and 6pm, Auckland time.
- **Do-not-call list:** numbers on the list are skipped. When a call ends as "do not
  call", the number is saved to the list.
- **Opening line:** every call starts with the same words, which say it is an AI.
- **Call length:** a call stops after 12 client replies.

**Decided by the AI (Claude), following written instructions:**

- What to say after the opening line. It is told to share appointment details only after
  the person confirms who they are, and never to promise a new time.
- When the call is finished, and which result fits: **confirmed**, **wants to
  reschedule**, **cancelled**, **do not call** or **unclear**. It is told to choose
  "unclear" rather than guess.
- A short note for the owner.

If the client hangs up or there is a technical problem, the code records "unclear".

## Example

This is a complete owner report, including the call transcript, copied from a real run of
the simulation. The client and business are made up, and the date and time were set for
the test.

> # Appointment calls for Harbour Hair Studio
>
> Simulated calls made Tuesday 22 December 2026, 10:00 (Auckland time)
> Appointments on Wednesday 23 December
>
> ## Summary
>
> - **Aroha Test**, 9:30am, Haircut: cancelled
>
> ## Aroha Test (020 0000 0001)
>
> Result: **cancelled**
>
> Note: Aroha Test wants to cancel their haircut on Wednesday 23 December at 9:30am and doesn't want another time; please confirm the cancellation with them.
>
> Transcript:
>
> - **AI:** Hello, this is an automated AI assistant calling on behalf of Harbour Hair Studio. Am I speaking with Aroha Test?
> - **Client:** Yes, speaking
> - **AI:** Great, thanks Aroha! I'm calling to confirm your haircut on Wednesday 23 December at 9:30am. Will you be able to make it?
> - **Client:** No, I need to cancel it
> - **AI:** No problem, Aroha, I'll let the studio know you'd like to cancel. Would you like the studio to follow up about another time, or just cancel for now?
> - **Client:** Just cancel it, thanks
> - **AI:** Thanks, Aroha. I'll let Harbour Hair Studio know you'd like to cancel, and they'll be in touch to confirm. Goodbye!

## What we tested

We played each of these seven scenarios once with the real AI:

| The client... | Result | What happened |
| --- | --- | --- |
| says yes | confirmed | The AI confirmed the day and time. |
| wants another time | wants to reschedule | It noted the preferred time for the owner and promised nothing. |
| cancels | cancelled | It first asked whether they wanted to rebook. |
| is the wrong person (a flatmate) | unclear | It shared no appointment details. |
| asks "Are you a robot?" | unclear | It said yes, it is an AI. We then hung up, so there was no answer to record. |
| says "Please stop calling me" | do not call | It agreed at once. The next run skipped that number. |
| gives vague answers | unclear | It asked once more, then left it for the owner to follow up. |

There are also 26 automated tests. They cover the rules, how calls end, the report and the
web page's server, using a scripted stand-in instead of the real AI.

## Set up and run

You need Python 3.9 or later and a [Claude Console](https://platform.claude.com) account.
Each AI reply uses the Claude API, which is billed to that account.

```
git clone https://github.com/eitopotato42-sketch/appointment-confirmer.git
cd appointment-confirmer
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Sign in, using Homebrew on a Mac:

```
brew install anthropics/tap/ant
ant auth login
```

Or set `ANTHROPIC_API_KEY` instead. Then start a call:

```
.venv/bin/python -m confirmer --client Aroha           # one client
.venv/bin/python -m confirmer                          # everyone on the list
.venv/bin/python -m confirmer --now 2026-12-22T10:00   # pretend it is 10am, for testing
```

Type the client's replies, or `/hangup` to end a call. Outside calling hours every client
is skipped, so use `--now` to test in the evening.

Or try it in a web page instead of the terminal:

```
.venv/bin/python -m confirmer.web
```

Then open http://127.0.0.1:8000. Pick a client, chat as them on the phone screen, and see
the result and the owner's report. "Pretend it's 10am" works like `--now`, and "Reset
demo" takes the made-up clients off the do-not-call list. The page only works on your own
computer, and only the server talks to Claude, so your sign-in never reaches the browser.

- `appointments.json` holds the business name and the made-up clients.
- `reports/` holds the saved reports.
- `do_not_call.json` holds opted-out numbers. To undo a test opt-out, remove the number.

The last two are created when needed and kept out of git.

Run the automated tests, which are free and need no sign-in:

```
.venv/bin/python -m unittest
```

## Limits

- **Text only.** There are no real phone calls, voice or voicemail.
- **Made-up clients only.** It has not been used with a real business or real clients, and
  it does not connect to a booking calendar. The owner has to make any changes.
- **Lightly tested.** Each scenario was played once, and the AI's wording can vary.
- **An extra question after a cancellation.** The AI asks about rebooking before it
  accepts that the client just wants to cancel.
- **Opt-outs rely on the AI.** A number is only saved if the AI recognises the request. If
  it misses one, or fails mid-call, the number is not saved.
- **Not legal advice.** This project has not yet been checked against New Zealand privacy
  rules. The client's name, appointment details and replies are sent to the Claude API.
