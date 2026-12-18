"""Argument models. extra='forbid' so a model cannot smuggle in extra fields
(for example a different caller_id). Field descriptions are what GET /tools shows."""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StrictStr


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class ListStudents(Args):
    name: Optional[StrictStr] = Field(None, description="Optional name to filter by (case-insensitive, partial match). Omit to list everyone the caller may act for.")


class StudentOnly(Args):
    student_id: StrictStr = Field(..., description="Student ID such as 'ST001'. Get it from list_students.")


class ListSessions(Args):
    student_id: StrictStr = Field(..., description="Student ID such as 'ST001'.")
    status: Optional[Literal["upcoming", "past"]] = Field(None, description="'upcoming' = scheduled and still in the future; 'past' = already happened. Omit for all sessions, including cancelled ones.")


class GetProgress(Args):
    student_id: StrictStr = Field(..., description="Student ID such as 'ST001'.")
    from_: Optional[StrictStr] = Field(None, alias="from", description="Start date, inclusive, format YYYY-MM-DD.")
    to: Optional[StrictStr] = Field(None, description="End date, inclusive, format YYYY-MM-DD.")


class SearchFaqs(Args):
    query: StrictStr = Field(..., min_length=1, max_length=300, description="The question in plain words, e.g. 'how much notice to reschedule'.")


class Reschedule(Args):
    session_id: StrictStr = Field(..., description="Session ID such as 'S005'. Get it from list_sessions.")
    new_datetime: StrictStr = Field(..., description="Full ISO-8601 date, time AND UTC offset, e.g. '2026-12-28T17:30:00+05:30'. Never guess a missing part: ask the user.")


class Escalate(Args):
    student_id: StrictStr = Field(..., description="Student ID such as 'ST001'.")
    reason: StrictStr = Field(..., min_length=1, max_length=100, description="Short category, e.g. 'mentor_change', 'schedule_conflict', 'wellbeing_concern', 'other'.")
    summary: StrictStr = Field(..., min_length=1, max_length=2000, description="What the coach needs to know, in the user's own facts. Do not invent details.")


class LogFeedback(Args):
    student_id: StrictStr = Field(..., description="Student ID such as 'ST001'.")
    text: StrictStr = Field(..., min_length=1, max_length=2000, description="The feedback or complaint, as the user said it.")
