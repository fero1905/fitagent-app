"""Additive version metadata; plan bodies and their workout records stay immutable."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import insert_for
from .models import PlanState, PlanVersion, WorkoutPlanRecord
from .schemas import ProfileInput
from .workout_agent import planning_context


def bootstrap_plan_states(db: Session) -> None:
    seen = set()
    for row in db.scalars(select(WorkoutPlanRecord).order_by(WorkoutPlanRecord.created_at.desc(), WorkoutPlanRecord.id)):
        if row.session_hash in seen:
            continue
        seen.add(row.session_hash)
        db.execute(insert_for(db, PlanState).values(session_hash=row.session_hash, active_plan_id=row.id,
                                            feedback_version=0).on_conflict_do_nothing())


def ensure_plan_state(db: Session, owner: str) -> PlanState:
    state = db.get(PlanState, owner)
    if state is None:
        latest = db.scalar(select(WorkoutPlanRecord).where(WorkoutPlanRecord.session_hash == owner)
                           .order_by(WorkoutPlanRecord.created_at.desc(), WorkoutPlanRecord.id).limit(1))
        db.execute(insert_for(db, PlanState).values(session_hash=owner, active_plan_id=latest.id if latest else None,
                                            feedback_version=0).on_conflict_do_nothing())
        state = db.get(PlanState, owner)
    return state


def register_generated_plan(db: Session, owner: str, plan, profile: ProfileInput) -> None:
    state = ensure_plan_state(db, owner)
    db.add(WorkoutPlanRecord(id=plan.id, session_hash=owner, created_at=plan.created_at.replace(tzinfo=None),
                             payload=plan.model_dump(mode="json")))
    db.flush()
    db.add(PlanVersion(plan_id=plan.id, parent_plan_id=None,
                       constraints=planning_context(profile, plan.avoid_movement_tags), changes=[]))
    state.active_plan_id = plan.id
    db.commit()
