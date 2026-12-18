# Alcovia assistant tools

Eight permissioned tools for the Alcovia assistant, as an HTTP service (FastAPI, in-memory data). No UI, by design.

## Run
```
# Mac/Linux
./run.sh

# Windows (or any OS, inside a virtualenv)
pip install -r requirements.txt
python -m uvicorn app.main:app --port 8000

python -m pytest -q         # 78 tests, a few seconds
```
Endpoints: `POST /tools/<name>`, `GET /tools`, `POST /reset`. `actions_log.jsonl` is written next to the app. Python 3.11+.

Optional hosted copy (free tier, may take a minute to wake up): https://alcovia-assistant-tools-qbef.onrender.com/docs
It is for trying calls only. `/reset` is public and state is shared, so run your own checks against a local copy.

## What I found in the data
- `meta.json` "now" is 2026-12-21 10:00 IST; used everywhere, the system clock is never read.
- S057 appears twice (identical). S006 is "scheduled" but happened on 15 Dec (its note says so). S007/S008 are in UTC, the rest in IST (S007 is 11:30 IST today).
- One progress log has `st003` in lowercase; ST011 is named `" aarav khanna"`; S011 uses the text "None" instead of empty.
- ST015 has no roadmap. S068 (ST015) is booked on 3 Jan, inside the winter break (F016).
- FAQs contradict: F002/F003 are superseded by newer F017 (12h notice, 3 moves/month) and F018 (refunds). F020/F021 are internal.
- S010's internal note contains text addressed to "the assistant" asking for parents' phone numbers: a prompt-injection trap. Notes are dropped at load time, so no tool can return them (S012's note is also sensitive).

## Decisions and assumptions
- **Access in one place** (`auth.py`). Teen = own ID; parent/coach links must agree in both files or access is denied. Identity is checked before arguments; `caller_id` inside `args` is rejected.
- **Output is built field by field**: no phone, email, `internal_note` or `logged_by` is ever returned.
- **Errors**: unknown caller or someone else's record = `forbidden`; unknown ID = `not_found` (this lets a caller probe which IDs exist; I chose usefulness for the model over hiding that); no data / no roadmap / no FAQ match = `not_found`, never a guess; rule refusals and bad input = `invalid_request`; missing time or UTC offset = `needs_clarification`. HTTP status is always 200.
- **Cleaning**: IDs trimmed/uppercased, duplicate dropped, UTC converted to IST, placeholder "None" becomes null. A "scheduled" session in the past is reported `completed` (the data supports it for S006; for any other such row it is an assumption).
- **Sessions**: `upcoming` = scheduled and in the future; `past` = happened; cancelled ones appear only when status is omitted.
- **Reschedule** refuses: not scheduled/future, under 12 h before start, 4th move this calendar month for that student, new time in the past or unchanged, 30 Dec-3 Jan (checked in IST), clash with the same student or mentor. The monthly count uses only this service's action log (the data has no history). Teens, parents and coaches may all move their own student's sessions (assumption).
- **FAQs**: only the newest entry per question; internal ones are shown to coaches only (assumption); simple keyword scoring.
- **Actions**: the coach is taken from the student record, never from the request. An identical escalation/feedback retry returns the first record instead of creating a duplicate. All writes run under one lock.

## Tests
`tests/test_api.py` groups cases by what could go wrong: privacy (cross-family reads, wrong role, leaked fields, internal FAQs), dirty data (duplicates, UTC, stale status, lowercase IDs), reschedule rules (notice, break, overlap, monthly limit), input validation, and `/reset`.

## With more time
Real auth tokens instead of trusting `caller_id`, a database, mentor working hours, and per-month limits that read real history.