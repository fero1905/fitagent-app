"""Feedback-scoped agent evaluation and atomic plan activation."""

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .errors import APIError
from .exercises import infer_note_health_conditions
from .models import PlanState, PlanVersion, Profile, WorkoutFeedbackRecord, WorkoutPlanRecord
from .plan_versions import ensure_plan_state
from .plans import WEEKDAYS, WorkoutPlan, validate_workout_plan
from .schemas import ProfileInput
from .workout_agent import RevisionContext, generate_agent_plan, logger, planning_context
from .workouts import list_workout_history, monday, owned_plan


class Change(BaseModel):
    day: str
    field: str
    exercise_id: str | None = None
    name_tr: str | None = None
    name_en: str | None = None
    before: int | str | None = None
    after: int | str | None = None


class VersionInfo(BaseModel):
    plan_id: str
    previous_plan_id: str | None
    active_plan_id: str | None
    is_active: bool
    changes: list[Change]


class RevisionResponse(BaseModel):
    decision: Literal["keep", "revise"]
    reason_code: str
    plan: WorkoutPlan
    previous_plan_id: str | None = None
    changes: list[Change] = []
    replayed: bool = False


class RevisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


def version_info(db: Session, owner: str, plan_id: str) -> VersionInfo:
    owned_plan(db, owner, plan_id)
    state = ensure_plan_state(db, owner)
    version = db.get(PlanVersion, plan_id)
    return VersionInfo(plan_id=plan_id, previous_plan_id=version.parent_plan_id if version else None,
                       active_plan_id=state.active_plan_id, is_active=state.active_plan_id == plan_id,
                       changes=version.changes if version else [])


def get_workout_progress(db: Session, owner: str, plan: WorkoutPlan) -> dict:
    """Last 28 UTC dates, current version only, no free text or identity data.

    Any stored pain report on an owned plan blocks revision, including reports
    outside the evaluation range. Editing the report is an explicit user action.
    """
    today = datetime.now(timezone.utc).date()
    start = max(today - timedelta(days=27), monday(plan.created_at.date()))
    history = list_workout_history(db, owner, start, today, plan_id=plan.id)
    by_date = {item.workout_date: item for item in history}
    pain = db.scalar(select(WorkoutFeedbackRecord.id).join(WorkoutPlanRecord).where(
        WorkoutPlanRecord.session_hash == owner, WorkoutFeedbackRecord.pain_reported.is_(True)).limit(1)) is not None
    entries = []
    selected = {item.day for item in plan.days}
    for index in range(max(0, (today - start).days + 1)):
        when = start + timedelta(days=index)
        day = WEEKDAYS[when.weekday()]
        if day not in selected:
            continue
        feedback = by_date.get(when)
        entries.append({"date": str(when), "day": day, "status": feedback.status if feedback else "unmarked",
                        "difficulty": feedback.difficulty if feedback else None})
    completed = sum(item["status"] == "completed" for item in entries)
    skipped = sum(item["status"] == "skipped" for item in entries)
    ratings = [item["difficulty"] for item in entries if item["status"] == "completed" and item["difficulty"] is not None]
    sufficient = bool(ratings) or completed + skipped >= 2
    data = {"plan_id": plan.id, "start_date": str(start), "end_date": str(today),
            "completed": completed, "skipped": skipped, "unmarked": len(entries) - completed - skipped,
            "rated_count": len(ratings), "average_difficulty": sum(ratings) / len(ratings) if ratings else None,
            "pain_reported": pain, "sufficient": sufficient,
            "revision_signal": any(score >= 4 for score in ratings) or (completed + skipped >= 2 and skipped / (completed + skipped) >= .5),
            "workouts": entries}
    data["history_token"] = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return data


def plan_changes(old: WorkoutPlan, new: WorkoutPlan, catalog) -> list[Change]:
    changes = []
    names = {item.id: item for item in catalog}
    old_days = {day.day: day for day in old.days}
    for day in sorted(new.days, key=lambda item: WEEKDAYS.index(item.day)):
        before = old_days[day.day]
        for field in ("warmup_seconds", "cooldown_seconds", "estimated_total_seconds"):
            if getattr(before, field) != getattr(day, field):
                changes.append(Change(day=day.day, field=field, before=getattr(before, field), after=getattr(day, field)))
        old_items, new_items = ({item.exercise_id: item for item in value.exercises} for value in (before, day))
        for identifier in sorted(old_items.keys() | new_items.keys()):
            exercise = names.get(identifier)
            common = dict(day=day.day, exercise_id=identifier, name_tr=exercise.name_tr if exercise else identifier,
                          name_en=exercise.name_en if exercise else identifier)
            if identifier not in new_items:
                changes.append(Change(**common, field="exercise_removed", before=identifier))
            elif identifier not in old_items:
                changes.append(Change(**common, field="exercise_added", after=identifier))
            else:
                for field in ("order", "sets", "repetitions", "duration_seconds", "rest_seconds"):
                    left, right = getattr(old_items[identifier], field), getattr(new_items[identifier], field)
                    if left != right:
                        changes.append(Change(**common, field=field, before=left, after=right))
    return changes


def replay_revision(db: Session, owner: str, parent: str) -> RevisionResponse | None:
    child = db.scalar(select(PlanVersion).where(PlanVersion.parent_plan_id == parent))
    state = db.get(PlanState, owner)
    if child is not None and state and state.active_plan_id == child.plan_id:
        plan = WorkoutPlan.model_validate(owned_plan(db, owner, child.plan_id).payload)
        return RevisionResponse(decision="revise", reason_code="already_revised", plan=plan,
                                previous_plan_id=parent, changes=child.changes, replayed=True)
    return None


def revise_plan(db: Session, owner: str, plan_id: str, catalog, client, timeout_seconds: float) -> RevisionResponse:
    row = owned_plan(db, owner, plan_id)
    old = WorkoutPlan.model_validate(row.payload)
    state = ensure_plan_state(db, owner)
    if state.active_plan_id != plan_id:
        replay = replay_revision(db, owner, plan_id)
        if replay:
            return replay
        raise APIError(409, "plan_not_current", "Only the active plan can be evaluated.")
    profile_row = db.get(Profile, owner)
    if profile_row is None:
        raise APIError(404, "profile_not_found", "Save a profile first.")
    profile = ProfileInput.model_validate(profile_row.payload)
    if profile.health_conditions or infer_note_health_conditions(profile.notes):
        raise APIError(422, "medical_clearance_required",
                       "A plan is not changed for this health condition without a doctor's advice.")
    constraints = planning_context(profile, old.avoid_movement_tags)
    version = db.get(PlanVersion, plan_id)
    if version is None:
        # Legacy plans have no snapshot. Freeze current constraints only after
        # validating the old plan against them; never infer missing equipment.
        checked = validate_workout_plan(old, profile, catalog, avoid_movement_tags=old.avoid_movement_tags)
        if not checked.valid:
            raise APIError(409, "profile_changed", "The profile no longer matches this plan.")
        version = PlanVersion(plan_id=plan_id, parent_plan_id=None, constraints=constraints, changes=[])
        db.add(version)
    if version.constraints != constraints:
        raise APIError(409, "profile_changed", "The profile no longer matches this plan.")
    expected_feedback = state.feedback_version
    history = get_workout_progress(db, owner, old)
    db.commit()  # Never keep a SQLite write transaction open during model calls.

    def keep(reason: str) -> RevisionResponse:
        logger.info("revision_keep reason=%s", reason)
        return RevisionResponse(decision="keep", reason_code=reason, plan=old)

    if history["pain_reported"]:
        return keep("pain_reported")
    if not history["sufficient"]:
        return keep("insufficient_history")

    def history_tool():
        live = get_workout_progress(db, owner, old)
        if live["history_token"] != history["history_token"]:
            raise APIError(409, "feedback_changed", "Feedback changed; evaluate again explicitly.")
        return live

    try:
        decision = generate_agent_plan(profile, catalog, avoid_movement_tags=old.avoid_movement_tags,
                                       client=client, timeout_seconds=timeout_seconds,
                                       revision=RevisionContext(old, history_tool))
    except APIError as exc:
        logger.info("revision_failed code=%s", exc.code)
        raise
    db.rollback()  # End the tool's read transaction; compare under a fresh write lock.
    with db.begin():
        # CAS takes SQLite's write lock and serializes feedback, profile and plan
        # writers. A concurrent/repeated revision cannot activate a second child.
        claimed = db.execute(update(PlanState).where(PlanState.session_hash == owner,
            PlanState.active_plan_id == plan_id, PlanState.feedback_version == expected_feedback)
            .values(feedback_version=PlanState.feedback_version)).rowcount
        if not claimed:
            db.expire_all()
            replay = replay_revision(db, owner, plan_id)
            if replay:
                return replay
            if get_workout_progress(db, owner, old)["pain_reported"]:
                return keep("pain_reported")
            raise APIError(409, "feedback_changed", "Plan or feedback changed; evaluate again explicitly.")
        live = get_workout_progress(db, owner, old)
        if live["pain_reported"]:
            return keep("pain_reported")
        current_profile = db.get(Profile, owner, populate_existing=True)
        if current_profile is None or planning_context(ProfileInput.model_validate(current_profile.payload), old.avoid_movement_tags) != constraints:
            raise APIError(409, "profile_changed", "Profile changed while evaluating.")
        if live["history_token"] != history["history_token"]:
            raise APIError(409, "feedback_changed", "Feedback changed while evaluating.")
        if decision.decision == "keep":
            return keep("agent_keep")
        if not live["revision_signal"]:
            return keep("no_revision_signal")
        new = decision.plan.model_copy(update={"protected_areas": old.protected_areas})
        # Separate final gate, even though the agent already ran its validator tool.
        checked = validate_workout_plan(new, profile, catalog, avoid_movement_tags=old.avoid_movement_tags)
        logger.info("revision_final_validation valid=%s", checked.valid)
        if not checked.valid:
            raise APIError(422, "invalid_plan", "The revision failed final validation.")
        changes = plan_changes(old, new, catalog)
        if not changes:
            return keep("unchanged")
        db.add(WorkoutPlanRecord(id=new.id, session_hash=owner, created_at=new.created_at.replace(tzinfo=None),
                                 payload=new.model_dump(mode="json")))
        db.flush()
        db.add(PlanVersion(plan_id=new.id, parent_plan_id=old.id, constraints=constraints,
                           changes=[item.model_dump() for item in changes]))
        db.execute(update(PlanState).where(PlanState.session_hash == owner).values(active_plan_id=new.id))
    return RevisionResponse(decision="revise", reason_code="feedback_revision", plan=new,
                            previous_plan_id=old.id, changes=changes)
