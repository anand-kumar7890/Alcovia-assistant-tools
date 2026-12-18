
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

IST = timezone(timedelta(hours=5, minutes=30))

LOG_PATH = Path(os.environ.get("ALCOVIA_LOG_PATH", ROOT / "actions_log.jsonl"))
EMPTY_TEXT = {"", "none", "null", "n/a", "na"}


def clean_id(value) -> str:
    return str(value).strip().upper()


def clean_text(value):
    """Strip; turn '', 'None', 'null' (placeholders in the sheet) into None."""
    if value is None:
        return None
    text = str(value).strip()
    return None if text.lower() in EMPTY_TEXT else text


def parse_dt(value: str) -> datetime:
    """ISO-8601 -> aware datetime in IST. Naive input is assumed to be IST (data only)."""
    dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST)
    return dt.astimezone(IST)


def iso(dt: datetime) -> str:
    return dt.astimezone(IST).isoformat()


def _load(name):
    with open(DATA_DIR / f"{name}.json", encoding="utf-8") as f:
        return json.load(f)


class Store:
    def __init__(self):
        self.lock = threading.RLock()
        self.reset()

    def reset(self):
        with self.lock:
            self.now = parse_dt(_load("meta")["now"])
            self.students = {}
            for s in _load("students"):
                name = " ".join(str(s["name"]).split())
                if name == name.lower():
                    name = name.title()
                sid = clean_id(s["student_id"])
                self.students[sid] = {
                    "student_id": sid, "name": name, "grade": s["grade"],
                    "coach_id": clean_id(s["coach_id"]), "status": s["status"],
                    "parent_ids": {clean_id(p) for p in s.get("parent_ids", [])},
                }
            self.parents = {clean_id(p["parent_id"]): {clean_id(i) for i in p["student_ids"]}
                            for p in _load("parents")}
            self.coaches = {clean_id(c["coach_id"]): {clean_id(i) for i in c["student_ids"]}
                            for c in _load("coaches")}
            self.roadmaps = {clean_id(r["student_id"]): r for r in _load("roadmaps")}
            self.sessions = {}
            for s in _load("sessions"):
                sid = clean_id(s["session_id"])
                if sid in self.sessions:  # S057 is in the file twice: keep the first
                    continue
                self.sessions[sid] = {
                    "session_id": sid, "student_id": clean_id(s["student_id"]),
                    "mentor_id": clean_id(s["mentor_id"]), "mentor_name": s["mentor_name"],
                    "type": s["type"], "start": parse_dt(s["start"]),
                    "duration_min": s["duration_min"], "status": s["status"],
                    "summary": clean_text(s.get("summary_for_family")),
                    # internal_note is deliberately dropped: no tool may ever return it.
                }
            self.progress = [{"log_id": p["log_id"], "student_id": clean_id(p["student_id"]),
                              "date": p["date"], "text": p["text"]} for p in _load("progress_logs")]
            self.faqs = _load("faqs")
            self.actions = []
            self._seq = {"task": 0, "feedback": 0}
            LOG_PATH.write_text("", encoding="utf-8")

    # ---- who may see whom (a link must be confirmed from BOTH sides, else deny) ----
    def is_known(self, caller_id: str, role: str) -> bool:
        return caller_id in {"teen": self.students, "parent": self.parents,
                             "coach": self.coaches}[role]

    def students_for(self, caller_id: str, role: str) -> set:
        if not self.is_known(caller_id, role):
            return set()
        if role == "teen":
            return {caller_id}
        if role == "parent":
            return {i for i in self.parents[caller_id]
                    if i in self.students and caller_id in self.students[i]["parent_ids"]}
        return {i for i in self.coaches[caller_id]
                if i in self.students and self.students[i]["coach_id"] == caller_id}

    def effective_status(self, session) -> str:
        """The sheet is stale: 'scheduled' in the past means it already happened (S006)."""
        if session["status"] == "scheduled" and session["start"] <= self.now:
            return "completed"
        return session["status"]

    def next_id(self, kind: str) -> str:
        self._seq[kind] += 1
        return f"{'T' if kind == 'task' else 'FB'}-{self._seq[kind]:04d}"

    def record_action(self, tool, caller_id, role, args, result):
        entry = {"seq": len(self.actions) + 1, "at": iso(self.now), "tool": tool,
                 "caller_id": caller_id, "role": role, "args": args, "result": result}
        self.actions.append(entry)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")


store = Store()
