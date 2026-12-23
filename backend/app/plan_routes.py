"""Session-owned plan generation and retrieval."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from . import repository
from .auth import current_session
from .database import get_db
from .errors import APIError
from .models import DemoSession, WorkoutPlanRecord
from .groq_client import GroqClient, get_groq_client
from .workout_agent import generate_weekly_plan, logger
from .exercises import (area_movement_tags, has_unrecognized_restriction, infer_note_areas,
                        infer_note_health_conditions, infer_note_movement_tags)
from .workouts import recent_pain_areas
from .plans import (PlanGenerationError, PlanGenerationRequest, WorkoutPlan,
                    create_workout_schedule, validate_workout_plan)
from .schemas import ErrorResponse, ProfileInput
from .plan_versions import register_generated_plan
from .revisions import RevisionRequest, RevisionResponse, VersionInfo, revise_plan, version_info

router = APIRouter(responses={status: {"model": ErrorResponse} for status in (401, 404, 409, 422, 429, 502, 503, 504)})
DB = Annotated[Session, Depends(get_db)]
Owner = Annotated[DemoSession, Depends(current_session)]
Groq = Annotated[GroqClient, Depends(get_groq_client)]


@router.post("/plans/generate", response_model=WorkoutPlan, status_code=201)
def generate_plan(request: Request, owner: Owner, db: DB, groq: Groq, payload: PlanGenerationRequest | None = None):
    saved_profile = repository.find_profile(db, owner.token_hash)
    if saved_profile is None:
        raise APIError(404, "profile_not_found", "No profile exists for this session.")
    profile = ProfileInput.model_validate(saved_profile.payload)
    constraints = payload or PlanGenerationRequest()
    if profile.health_conditions or infer_note_health_conditions(profile.notes):
        raise APIError(422, "medical_clearance_required",
                       "A plan is not generated for this health condition without a doctor's advice.")
    if has_unrecognized_restriction(profile.notes):
        raise APIError(422, "unrecognized_restriction",
                       "The note mentions pain or injury that cannot be enforced automatically.")
    # Checkboxes, the note and recently reported pain are all hard restrictions.
    areas = list(dict.fromkeys([*profile.injury_areas, *recent_pain_areas(db, owner.token_hash)]))
    effective_avoids = list(dict.fromkeys([
        *constraints.avoid_movement_tags, *infer_note_movement_tags(profile.notes),
        *area_movement_tags(areas),
    ]))
    try:
        if constraints.mode == "groq":
            plan = generate_weekly_plan(profile, request.app.state.catalog,
                                        avoid_movement_tags=effective_avoids,
                                        client=groq, timeout_seconds=request.app.state.settings.groq_timeout_seconds)
        else:
            plan = create_workout_schedule(profile, request.app.state.catalog,
                                           avoid_movement_tags=effective_avoids)
    except PlanGenerationError as exc:
        raise APIError(422, exc.code, "Not enough eligible exercises for a weekly plan.") from exc
    except APIError as exc:
        logger.info("agent_failed code=%s", exc.code)
        raise
    plan = plan.model_copy(update={
        "protected_areas": list(dict.fromkeys([*areas, *infer_note_areas(profile.notes)]))})
    checked = validate_workout_plan(plan, profile, request.app.state.catalog,
                                    avoid_movement_tags=effective_avoids)
    logger.info("plan_final_validation valid=%s mode=%s", checked.valid, constraints.mode)
    if not checked.valid:
        raise APIError(422, "invalid_plan", "The generated plan failed validation.",
                       [{"field": issue.field, "code": issue.code} for issue in checked.errors])
    register_generated_plan(db, owner.token_hash, plan, profile)
    return plan


@router.get("/plans/{plan_id}", response_model=WorkoutPlan)
def get_plan(plan_id: UUID, owner: Owner, db: DB):
    record = db.get(WorkoutPlanRecord, str(plan_id))
    if record is None or record.session_hash != owner.token_hash:
        raise APIError(404, "plan_not_found", "No plan exists for this session and ID.")
    return WorkoutPlan.model_validate(record.payload)


@router.get("/plans/{plan_id}/version", response_model=VersionInfo)
def get_version(plan_id: UUID, owner: Owner, db: DB):
    info = version_info(db, owner.token_hash, str(plan_id))
    db.commit()
    return info


@router.post("/plans/{plan_id}/revise", response_model=RevisionResponse)
def revise(plan_id: UUID, request: Request, owner: Owner, db: DB, groq: Groq, payload: RevisionRequest | None = None):
    return revise_plan(db, owner.token_hash, str(plan_id), request.app.state.catalog, groq,
                       request.app.state.settings.groq_timeout_seconds)
