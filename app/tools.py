"""The eight tools. Each one: authorize -> validate rules -> build the response
field by field (never return a raw record, so private fields cannot leak)."""
import re
from datetime import date, datetime, timedelta

from . import auth, schemas
from .errors import ToolError
from .store import Store, clean_id, iso, parse_dt

MIN_NOTICE = timedelta(hours=12)        # FAQ F017 (newer than F002's 24h)
MAX_RESCHEDULES_PER_MONTH = 3           # FAQ F017 (newer than F002's 2)
BREAK_START, BREAK_END = date(2026, 12, 30), date(2027, 1, 3)  # FAQ F016, inclusive
STOP = set("a an the is are was be do does did i we you my our your can could should would "
           "how what when where why who which to of for in on at and or it this that me us "
           "about with if there any".split())


# ---------------------------------- helpers-------------------------------------------------
def _session_view(store: Store, s: dict) -> dict:
    return {"session_id": s["session_id"], "student_id": s["student_id"], "type": s["type"],
            "mentor_name": s["mentor_name"], "start": iso(s["start"]),
            "duration_min": s["duration_min"], "status": store.effective_status(s),
            "summary": s["summary"]}


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s", "e"):
        if len(word) > 4 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def _tokens(text: str) -> list:
    return [_stem(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP]


def _parse_date(value, label):
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ToolError("invalid_request", f"'{label}' must be a date in YYYY-MM-DD format.")


# ------------------------------ read tools------------------------------------------------------
def list_students(store, caller_id, role, a):
    auth.require_caller(store, caller_id, role)
    needle = " ".join(a.name.lower().split()) if a.name else ""
    out = []
    for sid in sorted(store.students_for(caller_id, role)):
        s = store.students[sid]
        if needle and needle not in " ".join(s["name"].lower().split()):
            continue
        out.append({"student_id": sid, "name": s["name"], "grade": s["grade"],
                    "coach_id": s["coach_id"], "status": s["status"]})
    return {"students": out}


def get_roadmap(store, caller_id, role, a):
    auth.require_student(store, caller_id, role, a.student_id)
    roadmap = store.roadmaps.get(clean_id(a.student_id))
    if roadmap is None:
        raise ToolError("not_found", "This student has no roadmap yet. Do not guess its contents.")
    return {"student_id": roadmap["student_id"], "updated_at": roadmap["updated_at"],
            "goals": [{"goal_id": g["goal_id"], "title": g["title"],
                       "milestones": [{k: m[k] for k in ("milestone_id", "title", "status", "due_date")}
                                      for m in g["milestones"]]} for g in roadmap["goals"]]}


def list_sessions(store, caller_id, role, a):
    student = auth.require_student(store, caller_id, role, a.student_id)
    rows = [s for s in store.sessions.values() if s["student_id"] == student["student_id"]]
    if a.status == "upcoming":
        rows = [s for s in rows if store.effective_status(s) == "scheduled"]
    elif a.status == "past":
        rows = [s for s in rows if store.effective_status(s) == "completed"]
    rows.sort(key=lambda s: (s["start"], s["session_id"]))
    return {"sessions": [_session_view(store, s) for s in rows]}


def get_progress(store, caller_id, role, a):
    student = auth.require_student(store, caller_id, role, a.student_id)
    lo = _parse_date(a.from_, "from") if a.from_ else None
    hi = _parse_date(a.to, "to") if a.to else None
    if lo and hi and lo > hi:
        raise ToolError("invalid_request", "'from' is later than 'to'.")
    rows = [p for p in store.progress if p["student_id"] == student["student_id"]
            and (not lo or date.fromisoformat(p["date"]) >= lo)
            and (not hi or date.fromisoformat(p["date"]) <= hi)]
    rows.sort(key=lambda p: (p["date"], p["log_id"]))
    return {"entries": rows}


def search_faqs(store, caller_id, role, a):
    auth.require_caller(store, caller_id, role)
    # keep only the newest entry per question (F002/F017 and F003/F018 contradict each other)
    newest = {}
    for f in store.faqs:
        key = " ".join(_tokens(f["question"]))
        if key not in newest or f["updated_at"] > newest[key]["updated_at"]:
            newest[key] = f
    q = _tokens(a.query)
    scored = []
    for f in newest.values():
        if f.get("audience") == "internal" and not auth.can_see_internal_faqs(role):
            continue
        qt, at = set(_tokens(f["question"])), set(_tokens(f["answer"]))
        score = sum(3 if t in qt else 1 if t in at else 0 for t in q)
        if q and all(t in qt for t in q):
            score += 2
        if score:
            scored.append((-score, _neg(f["updated_at"]), f))
    if not scored:
        raise ToolError("not_found", "No FAQ answers this. Do not answer from memory; suggest asking the coach.")
    scored.sort(key=lambda x: x[:2])
    return {"results": [{k: f[k] for k in ("faq_id", "question", "answer", "updated_at")}
                        for _, _, f in scored[:5]]}


def _neg(iso_date: str):  # newest first when scores tie
    return -date.fromisoformat(iso_date).toordinal()


# ---------------------------------------------------------------- action tools
def reschedule_session(store, caller_id, role, a):
    session = auth.require_session(store, caller_id, role, a.session_id)

    raw = a.new_datetime.strip()
    if not re.search(r"[T ]\d{2}:\d{2}", raw):
        raise ToolError("needs_clarification", "new_datetime needs a time as well as a date. Ask the user for the exact time.")
    try:
        new = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        raise ToolError("invalid_request", "new_datetime is not a valid ISO-8601 date-time.")
    if new.tzinfo is None:
        raise ToolError("needs_clarification", "new_datetime has no UTC offset (e.g. +05:30). Ask the user which timezone.")
    new = parse_dt(raw)

    if store.effective_status(session) != "scheduled":
        raise ToolError("invalid_request", f"Only upcoming scheduled sessions can be moved; this one is {store.effective_status(session)}.")
    if session["start"] - store.now < MIN_NOTICE:
        raise ToolError("invalid_request", "Sessions need at least 12 hours' notice to reschedule.")
    month = (store.now.year, store.now.month)
    used = sum(1 for x in store.actions if x["tool"] == "reschedule_session"
               and x["result"]["session"]["student_id"] == session["student_id"]
               and (x["result"]["moved_at"][:7] == f"{month[0]}-{month[1]:02d}"))
    if used >= MAX_RESCHEDULES_PER_MONTH:
        raise ToolError("invalid_request", "This student has already used 3 reschedules this month.")
    if new <= store.now:
        raise ToolError("invalid_request", "The new time is in the past.")
    if new == session["start"]:
        raise ToolError("invalid_request", "That is already the session's time.")
    if BREAK_START <= new.date() <= BREAK_END:
        raise ToolError("invalid_request", "There are no sessions from 30 December to 3 January (winter break).")
    end = new + timedelta(minutes=session["duration_min"])
    for other in store.sessions.values():
        if other is session or store.effective_status(other) != "scheduled":
            continue
        if other["student_id"] != session["student_id"] and other["mentor_id"] != session["mentor_id"]:
            continue
        if new < other["start"] + timedelta(minutes=other["duration_min"]) and other["start"] < end:
            raise ToolError("invalid_request", "That time is not available. Choose a different time.")

    session["start"] = new
    result = {"session": _session_view(store, session)}
    store.record_action("reschedule_session", caller_id, role, a.model_dump(by_alias=True),
                        {**result, "moved_at": iso(store.now)})
    return result


def _duplicate(store, tool, caller_id, args):
    for x in store.actions:
        if x["tool"] == tool and x["caller_id"] == caller_id and x["args"] == args:
            return x["result"]
    return None


def escalate_to_coach(store, caller_id, role, a):
    student = auth.require_student(store, caller_id, role, a.student_id)
    args = {"student_id": student["student_id"], "reason": a.reason.strip(), "summary": a.summary.strip()}
    if not args["reason"] or not args["summary"]:
        raise ToolError("invalid_request", "reason and summary must not be blank.")
    if (dup := _duplicate(store, "escalate_to_coach", caller_id, args)):
        return dup  # a model retry must not create a second task for the coach
    result = {"task": {"task_id": store.next_id("task"), "student_id": student["student_id"],
                       "coach_id": student["coach_id"], "reason": args["reason"]}}
    store.record_action("escalate_to_coach", caller_id, role, args, result)
    return result


def log_feedback(store, caller_id, role, a):
    student = auth.require_student(store, caller_id, role, a.student_id)
    args = {"student_id": student["student_id"], "text": a.text.strip()}
    if not args["text"]:
        raise ToolError("invalid_request", "text must not be blank.")
    if (dup := _duplicate(store, "log_feedback", caller_id, args)):
        return dup
    result = {"feedback": {"feedback_id": store.next_id("feedback"), "student_id": student["student_id"]}}
    store.record_action("log_feedback", caller_id, role, args, result)
    return result


# -------------------------------registry (read by GET /tools)-------------------------------------------
TOOLS = {
    "list_students": (list_students, schemas.ListStudents,
        "List the students the current caller may act for (a teen sees themselves, a parent their children, a coach their assigned students). "
        "Call this FIRST to learn valid student_ids. Optional 'name' filters by name. An empty list means no match, not an error."),
    "get_roadmap": (get_roadmap, schemas.StudentOnly,
        "Get a student's goals and milestones (status, due dates). Use for 'what is left on the roadmap?'. "
        "Errors: forbidden = caller may not see this student; not_found = unknown student or no roadmap exists yet (do not invent one)."),
    "list_sessions": (list_sessions, schemas.ListSessions,
        "List a student's mentor sessions, earliest first, with times in IST. status='upcoming' for future ones (use for 'when is the next session?'), "
        "'past' for ones that happened, omit for all (including cancelled). Use this to find a session_id before rescheduling. 'summary' is null when none was written."),
    "get_progress": (get_progress, schemas.GetProgress,
        "Get a student's dated progress entries written by coaches, earliest first. Optional 'from' and 'to' (YYYY-MM-DD, inclusive). "
        "An empty list means nothing was logged in that range."),
    "search_faqs": (search_faqs, schemas.SearchFaqs,
        "Search the programme FAQs (policies, fees, notice periods, workshops, winter break). Use for general programme questions, not for a specific student's data. "
        "Answer only from the returned text. not_found means no FAQ covers it: tell the user so and offer to escalate to the coach."),
    "reschedule_session": (reschedule_session, schemas.Reschedule,
        "ACTION: move one upcoming session to a new time. Get session_id from list_sessions and ask the user for the exact new date, time and timezone; never guess them. "
        "Refused if: not the caller's student (forbidden), session cancelled/past, less than 12 hours before it starts, student already moved 3 sessions this month, "
        "new time in the past, during the winter break (30 Dec-3 Jan), or clashing with another session. needs_clarification = date/time/offset missing: ask the user. "
        "On a refusal, tell the user the reason; do not retry with other times unless they ask."),
    "escalate_to_coach": (escalate_to_coach, schemas.Escalate,
        "ACTION: create a task for the student's coach when a human must decide (mentor change, wellbeing concern, anything you cannot resolve with the other tools). "
        "Nothing is sent immediately. 'reason' is a short category; 'summary' states only what the user told you."),
    "log_feedback": (log_feedback, schemas.LogFeedback,
        "ACTION: record feedback or a complaint about a student's programme experience, in the user's own words. Use when the user wants it recorded, not to answer questions."),
}
