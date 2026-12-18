"""Every access rule lives here. Tools never decide who may see what."""
from .errors import ToolError
from .store import Store, clean_id


def require_caller(store: Store, caller_id: str, role: str):
    if not store.is_known(caller_id, role):
        raise ToolError("forbidden", "Caller is not recognised for this role.")


def require_student(store: Store, caller_id: str, role: str, student_id) -> dict:
    require_caller(store, caller_id, role)
    sid = clean_id(student_id)
    if sid not in store.students:
        raise ToolError("not_found", "No student with that student_id.")
    if sid not in store.students_for(caller_id, role):
        raise ToolError("forbidden", "You do not have access to this student.")
    return store.students[sid]


def require_session(store: Store, caller_id: str, role: str, session_id) -> dict:
    require_caller(store, caller_id, role)
    session = store.sessions.get(clean_id(session_id))
    if session is None:
        raise ToolError("not_found", "No session with that session_id.")
    require_student(store, caller_id, role, session["student_id"])
    return session


def can_see_internal_faqs(role: str) -> bool:
    return role == "coach"
