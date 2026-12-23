"""Session-owned feedback and calendar-week progress, independent of HTTP and Groq."""

import re
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from .database import insert_for
from .auth import utc_now
from .errors import APIError
from .models import PlanState, WorkoutFeedbackRecord, WorkoutPainArea, WorkoutPlanRecord
from .plans import WEEKDAYS, WorkoutPlan
from .schemas import BodyArea

# A reported pain keeps its area out of new plans for this long.
PAIN_MEMORY_DAYS = 28


class WorkoutModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FeedbackInput(WorkoutModel):
    status: Literal["completed", "skipped"]
    difficulty: int | None = Field(default=None, ge=1, le=5, strict=True)
    pain_reported: bool = Field(strict=True)
    note: str = Field(default="", max_length=500)
    pain_areas: list[BodyArea] = Field(default_factory=list, max_length=8)

    @field_validator("pain_areas")
    @classmethod
    def distinct_areas(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))


class FeedbackResponse(FeedbackInput):
    workout_id: str
    plan_id: str
    day: str
    workout_date: date
    created_at: datetime
    updated_at: datetime


class ScheduledWorkout(WorkoutModel):
    workout_id: str
    plan_id: str
    day: str
    workout_date: date
    feedback: FeedbackResponse | None


class ProgressResponse(WorkoutModel):
    plan_id: str | None
    week_start: date
    week_end: date
    planned: int
    completed: int
    skipped: int
    unmarked: int
    completion_rate: float | None
    workouts: list[ScheduledWorkout]
    history: list[FeedbackResponse]


def monday(value: date) -> date:
    return value - timedelta(days=value.weekday())


def workout_id(plan_id: str, day: str, workout_date: date) -> str:
    return f"{plan_id}:{day}:{workout_date.isoformat()}"


def owned_plan(db: Session, owner: str, plan_id: str) -> WorkoutPlanRecord:
    row = db.scalar(select(WorkoutPlanRecord).where(
        WorkoutPlanRecord.id == plan_id, WorkoutPlanRecord.session_hash == owner))
    if row is None:
        raise APIError(404, "plan_not_found", "No plan exists for this session and ID.")
    return row


def feedback_response(db: Session, row: WorkoutFeedbackRecord) -> FeedbackResponse:
    pain = db.get(WorkoutPainArea, row.id)
    return FeedbackResponse(pain_areas=pain.areas if pain else [], workout_id=row.id, plan_id=row.plan_id, day=row.day, workout_date=row.workout_date,
                            status=row.status, difficulty=row.difficulty, pain_reported=row.pain_reported,
                            note=row.note, created_at=row.created_at.replace(tzinfo=timezone.utc),
                            updated_at=row.updated_at.replace(tzinfo=timezone.utc))


def check_range(start_date: date, end_date: date) -> None:
    if start_date > end_date or (end_date - start_date).days > 365:
        raise APIError(422, "invalid_date_range", "Use an ordered date range of at most 366 days.")


def list_workout_history(db: Session, owner: str, start_date: date, end_date: date,
                         *, plan_id: str | None = None) -> list[FeedbackResponse]:
    """Inclusive calendar dates; only the supplied authenticated owner's records.

    owner is the server's token digest, never a model/user-supplied owner field.
    This service is intentionally not registered as an agent tool.
    """
    check_range(start_date, end_date)
    if plan_id is not None:
        owned_plan(db, owner, plan_id)
    query = (select(WorkoutFeedbackRecord).join(WorkoutPlanRecord)
             .where(WorkoutPlanRecord.session_hash == owner,
                    WorkoutFeedbackRecord.workout_date.between(start_date, end_date)))
    if plan_id is not None:
        query = query.where(WorkoutFeedbackRecord.plan_id == plan_id)
    rows = db.scalars(query.order_by(WorkoutFeedbackRecord.workout_date.desc(), WorkoutFeedbackRecord.id)).all()
    return [feedback_response(db, row) for row in rows]


def recent_pain_areas(db: Session, owner: str) -> list[str]:
    """Body areas this owner reported pain in during the last PAIN_MEMORY_DAYS."""
    since = datetime.now(timezone.utc).date() - timedelta(days=PAIN_MEMORY_DAYS - 1)
    rows = db.scalars(
        select(WorkoutPainArea.areas)
        .join(WorkoutFeedbackRecord, WorkoutFeedbackRecord.id == WorkoutPainArea.feedback_id)
        .join(WorkoutPlanRecord, WorkoutPlanRecord.id == WorkoutFeedbackRecord.plan_id)
        .where(WorkoutPlanRecord.session_hash == owner, WorkoutFeedbackRecord.pain_reported.is_(True),
               WorkoutFeedbackRecord.workout_date >= since))
    return sorted({area for areas in rows for area in areas})


def save_feedback(db: Session, owner: str, identifier: str, payload: FeedbackInput) -> FeedbackResponse:
    try:
        plan_id, day, raw_date = identifier.split(":")
        if str(UUID(plan_id)) != plan_id or day not in WEEKDAYS or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_date):
            raise ValueError
        workout_date = date.fromisoformat(raw_date)
    except (ValueError, TypeError):
        raise APIError(422, "invalid_workout_id", "Use a plan ID, selected weekday and ISO date.") from None
    row = owned_plan(db, owner, plan_id)
    plan = WorkoutPlan.model_validate(row.payload)
    if (day not in {item.day for item in plan.days} or WEEKDAYS[workout_date.weekday()] != day or
            monday(workout_date) < monday(row.created_at.date())):
        raise APIError(422, "invalid_workout_date", "The date must match a plan day in its first week or later.")
    now = utc_now()
    values = payload.model_dump(exclude={"pain_areas"})
    statement = insert_for(db, WorkoutFeedbackRecord).values(
        id=identifier, plan_id=plan_id, day=day, workout_date=workout_date,
        **values, created_at=now, updated_at=now)
    db.execute(statement.on_conflict_do_update(index_elements=[WorkoutFeedbackRecord.id],
                                              set_={**values, "updated_at": now}))
    db.execute(delete(WorkoutPainArea).where(WorkoutPainArea.feedback_id == identifier))
    if payload.pain_reported and payload.pain_areas:
        db.add(WorkoutPainArea(feedback_id=identifier, areas=payload.pain_areas))
    db.execute(update(PlanState).where(PlanState.session_hash == owner)
               .values(feedback_version=PlanState.feedback_version + 1))
    db.commit()
    db.expire_all()
    return feedback_response(db, db.get(WorkoutFeedbackRecord, identifier))


def get_progress(db: Session, owner: str, week_start: date, *, plan_id: str | None = None,
                 start_date: date | None = None, end_date: date | None = None) -> ProgressResponse:
    if week_start.weekday() != 0 or week_start < date(1900, 1, 1) or week_start > date(9998, 12, 1):
        raise APIError(422, "invalid_week_start", "week_start must be a Monday from 1900 through 9998.")
    week_end = week_start + timedelta(days=6)
    history_start = start_date or week_start - timedelta(days=56)
    history_end = end_date or week_end
    check_range(history_start, history_end)
    if plan_id is not None:
        row = owned_plan(db, owner, plan_id)
    else:
        row = db.scalar(select(WorkoutPlanRecord).where(
            WorkoutPlanRecord.session_hash == owner,
            WorkoutPlanRecord.created_at < datetime.combine(week_end + timedelta(days=1), datetime.min.time())
        ).order_by(WorkoutPlanRecord.created_at.desc(), WorkoutPlanRecord.id).limit(1))
    workouts: list[ScheduledWorkout] = []
    if row is not None and monday(row.created_at.date()) <= week_start:
        plan = WorkoutPlan.model_validate(row.payload)
        feedback = {item.workout_id: item for item in list_workout_history(db, owner, week_start, week_end, plan_id=row.id)}
        for item in sorted(plan.days, key=lambda item: WEEKDAYS.index(item.day)):
            day_date = week_start + timedelta(days=WEEKDAYS.index(item.day))
            identifier = workout_id(row.id, item.day, day_date)
            workouts.append(ScheduledWorkout(workout_id=identifier, plan_id=row.id, day=item.day,
                                               workout_date=day_date, feedback=feedback.get(identifier)))
    completed = sum(item.feedback is not None and item.feedback.status == "completed" for item in workouts)
    skipped = sum(item.feedback is not None and item.feedback.status == "skipped" for item in workouts)
    planned = len(workouts)
    return ProgressResponse(plan_id=row.id if row else None, week_start=week_start, week_end=week_end,
                            planned=planned, completed=completed, skipped=skipped,
                            unmarked=planned - completed - skipped,
                            completion_rate=completed / planned if planned else None, workouts=workouts,
                            history=list_workout_history(db, owner, history_start, history_end, plan_id=plan_id))
