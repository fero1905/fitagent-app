from datetime import date, datetime

from sqlalchemy import JSON, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class DemoSession(Base):
    __tablename__ = "sessions"

    # Only a one-way digest is persisted, never the bearer token.
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class Profile(Base):
    __tablename__ = "profiles"

    session_hash: Mapped[str] = mapped_column(
        ForeignKey("sessions.token_hash", ondelete="CASCADE"), primary_key=True
    )
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class WorkoutPlanRecord(Base):
    __tablename__ = "workout_plans"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_hash: Mapped[str] = mapped_column(
        ForeignKey("sessions.token_hash", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)


class WorkoutFeedbackRecord(Base):
    __tablename__ = "workout_feedback"
    __table_args__ = (
        UniqueConstraint("plan_id", "day", "workout_date"),
        CheckConstraint("status IN ('completed', 'skipped')"),
        CheckConstraint("difficulty IS NULL OR difficulty BETWEEN 1 AND 5"),
    )

    id: Mapped[str] = mapped_column(String(51), primary_key=True)
    plan_id: Mapped[str] = mapped_column(ForeignKey("workout_plans.id", ondelete="CASCADE"), index=True)
    day: Mapped[str] = mapped_column(String(3), nullable=False)
    workout_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(9), nullable=False)
    difficulty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pain_reported: Mapped[bool] = mapped_column(Boolean, nullable=False)
    note: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class WorkoutPainArea(Base):
    """Where it hurt, for a feedback row. Separate so old databases need no migration."""

    __tablename__ = "workout_pain_areas"

    feedback_id: Mapped[str] = mapped_column(
        ForeignKey("workout_feedback.id", ondelete="CASCADE"), primary_key=True)
    areas: Mapped[list] = mapped_column(JSON, nullable=False)


class PlanState(Base):
    __tablename__ = "plan_state"

    session_hash: Mapped[str] = mapped_column(ForeignKey("sessions.token_hash", ondelete="CASCADE"), primary_key=True)
    active_plan_id: Mapped[str | None] = mapped_column(ForeignKey("workout_plans.id"), nullable=True)
    feedback_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class PlanVersion(Base):
    __tablename__ = "plan_versions"

    plan_id: Mapped[str] = mapped_column(ForeignKey("workout_plans.id", ondelete="CASCADE"), primary_key=True)
    # One parent can produce at most one revision, even under concurrent requests.
    parent_plan_id: Mapped[str | None] = mapped_column(ForeignKey("workout_plans.id"), unique=True, nullable=True)
    constraints: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    changes: Mapped[list] = mapped_column(JSON, nullable=False)
