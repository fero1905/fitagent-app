"""Bounded local tool loop; profile constraints always come from the server."""

import hashlib
import json
import logging
import math
import random
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from time import monotonic
from typing import Callable, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .errors import APIError
from .exercises import (Exercise, MuscleGroup, _goal_score, area_movement_tags, infer_note_movement_tags,
                        infer_note_preferences, search_exercises)
from .groq_client import GroqClient
from .plans import (PlanGenerationError, PlanIssue, PlanValidationResult, WorkoutPlan,
                    create_workout_schedule, validate_workout_plan, PlannedExercise, WorkoutDay,
                    WARMUP_SECONDS, COOLDOWN_SECONDS, WEEKDAYS, _estimated_seconds, _movement_seconds)
from .schemas import ProfileInput

PROMPT_VERSION = "workout-agent-v2"
PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "workout_agent_v2.txt"
MAX_MODEL_CALLS = 12
MAX_TOOL_CALLS = 20
MAX_PLAN_ATTEMPTS = 3
MAX_AGENT_SECONDS = 120
logger = logging.getLogger("fitagent.agent")


def compact_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def configure_agent_logging() -> None:
    """Make the allowlisted demo events visible under the standard uvicorn CLI."""
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(name)s %(message)s"))
        logger.addHandler(handler)


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SearchArguments(Arguments):
    muscle_groups: list[MuscleGroup] = Field(default_factory=list, max_length=11)
    limit: int = Field(default=12, ge=3, le=50)


class ScheduleArguments(Arguments):
    candidate_ids: list[str] = Field(min_length=3, max_length=50)


class ValidateArguments(Arguments):
    draft_id: str = Field(pattern=r"^draft_[0-9a-f]{32}$")


class PlanAnswer(ValidateArguments):
    pass


class RevisionAnswer(Arguments):
    decision: Literal["keep", "revise"]
    history_token: str
    draft_id: str | None = None


class ProgressArguments(Arguments):
    pass  # Owner, plan version and date range are supplied exclusively by the server.


class AgentRevisionDecision(Arguments):
    decision: Literal["keep", "revise"]
    history_token: str
    plan: WorkoutPlan | None = None


@dataclass
class RevisionContext:
    current_plan: WorkoutPlan
    get_progress: Callable[[], dict]


class ToolFunction(Arguments):
    name: str = Field(max_length=80)
    arguments: str = Field(max_length=64_000)


class ToolCall(Arguments):
    id: str = Field(min_length=1, max_length=128)
    type: Literal["function"]
    function: ToolFunction


TOOL_ARGUMENTS = {
    "search_exercises": SearchArguments,
    "create_workout_schedule": ScheduleArguments,
    "validate_workout_plan": ValidateArguments,
}
TOOL_DESCRIPTIONS = {
    "search_exercises": "Find eligible exercises under fixed server profile constraints; optionally narrow muscle groups.",
    "create_workout_schedule": "Run the Python planner on distinct IDs previously returned by search_exercises.",
    "validate_workout_plan": "Validate a server-held draft using only its draft_id from create_workout_schedule.",
}


def tool_schemas(revision: bool = False, *, allowed_names: set[str] | None = None,
                 candidate_limit: int = 12) -> list[dict]:
    arguments = dict(TOOL_ARGUMENTS)
    descriptions = dict(TOOL_DESCRIPTIONS)
    if revision:
        arguments["get_workout_progress"] = ProgressArguments
        descriptions["get_workout_progress"] = "Read server-scoped structured workout feedback. No identity/date parameters. Call this first."
    schemas = []
    for name, model in arguments.items():
        if allowed_names is not None and name not in allowed_names:
            continue
        parameters = model.model_json_schema()
        if name == "search_exercises":
            parameters["properties"]["limit"].update(default=min(12, candidate_limit), maximum=candidate_limit)
        if name == "create_workout_schedule":
            parameters["properties"]["candidate_ids"]["maxItems"] = candidate_limit
        schemas.append({"type": "function", "function": {
            "name": name, "description": descriptions[name], "parameters": parameters}})
    return schemas


def diverse_candidates(items: list[Exercise], limit: int) -> list[Exercise]:
    """Select only pre-filtered items; balance primary muscles before rank ties.

    Prefer the least represented primary muscle, then newly covered muscles,
    then a new exercise type. Original goal/ID search order breaks remaining ties.
    A smaller limit never loosens eligibility or invents missing muscle groups.
    """
    remaining = list(enumerate(items))
    selected = []
    counts: dict[str, int] = {}
    covered: set[str] = set()
    types: set[str] = set()
    while remaining and len(selected) < limit:
        rank, item = min(remaining, key=lambda pair: (
            counts.get(pair[1].muscle_groups[0], 0),
            -len(set(pair[1].muscle_groups) - covered),
            -int(pair[1].exercise_type not in types), pair[0]))
        remaining.remove((rank, item))
        selected.append(item)
        primary = item.muscle_groups[0]
        counts[primary] = counts.get(primary, 0) + 1
        covered.update(item.muscle_groups)
        types.add(item.exercise_type)
    return selected


def plan_summary(plan: WorkoutPlan) -> dict:
    """No prescriptions, plan metadata or repeated per-day exercise ID lists."""
    return {"days": {day.day: {"seconds": day.estimated_total_seconds,
                               "exercises": len(day.exercises),
                               "sets": sum(item.sets for item in day.exercises)} for day in plan.days},
            "exercise_ids": sorted({item.exercise_id for day in plan.days for item in day.exercises})}


def planning_context(profile: ProfileInput, avoided: list[str]) -> dict:
    # Include the user's requested planning note, but never identity/session data.
    note_tags = infer_note_movement_tags(profile.notes)
    effective_avoids = list(dict.fromkeys([*avoided, *note_tags, *area_movement_tags(profile.injury_areas)]))
    return {"goal": profile.goal, "level": profile.level, "days": profile.days,
            "duration_minutes": profile.duration_minutes, "location": profile.location,
            "equipment": profile.equipment, "personal_note": profile.notes,
            "avoid_movement_tags": effective_avoids}


def model_context(profile: ProfileInput, avoided: list[str]) -> dict:
    """What the model may see: no name, birth date, note text or session data.

    planning_context() above stays unchanged because it is the stored version
    snapshot that revisions compare against.
    """
    born, today = profile.birth_date, date.today()
    effective = list(dict.fromkeys([*avoided, *infer_note_movement_tags(profile.notes),
                                    *area_movement_tags(profile.injury_areas)]))
    return {"goal": profile.goal, "additional_goals": profile.additional_goals,
            "age_years": today.year - born.year - ((today.month, today.day) < (born.month, born.day)),
            "height_cm": profile.height_cm, "weight_kg": profile.weight_kg, "level": profile.level,
            "days": profile.days, "duration_minutes": profile.duration_minutes,
            "location": profile.location, "equipment": profile.equipment,
            **infer_note_preferences(profile.notes),
            "avoid_movement_tags": effective}


def _failure(code: str, status: int = 502) -> APIError:
    return APIError(status, code, "The workout agent could not produce a valid plan.")


def generate_agent_plan(profile: ProfileInput, catalog: tuple[Exercise, ...], *,
                        avoid_movement_tags: list[str], client: GroqClient,
                        timeout_seconds: float, revision: RevisionContext | None = None,
                        prompt_override: Path | None = None,
                        candidate_limit: int | None = None) -> WorkoutPlan | AgentRevisionDecision:
    prompt_path = prompt_override or (PROMPT_PATH if revision is None else PROMPT_PATH.with_name("workout_revision_v2.txt"))
    prompt_version = PROMPT_VERSION if revision is None else "workout-revision-v2"
    if prompt_override:
        prompt_version = prompt_override.stem.replace('_', '-')
    arguments_by_name = dict(TOOL_ARGUMENTS)
    if revision:
        arguments_by_name["get_workout_progress"] = ProgressArguments
    if candidate_limit is None:
        candidate_limit = getattr(getattr(client, "settings", None), "groq_candidate_limit", 12)
    if type(candidate_limit) is not int or not 3 <= candidate_limit <= 50:
        raise ValueError("candidate_limit must be between 3 and 50")
    context = {"planning_data": model_context(profile, avoid_movement_tags)}
    if revision:
        context["current_plan_summary"] = plan_summary(revision.current_plan)
    messages = [
        {"role": "system", "content": prompt_path.read_text(encoding="utf-8")},
        {"role": "user", "content": compact_json(context)},
    ]
    started = monotonic()
    plan_id, created_at = str(uuid4()), datetime.now(timezone.utc)
    issued_ids: set[str] = set()
    completed_tools: set[str] = set()
    call_ids: set[str] = set()
    reviewed: dict[str, PlanValidationResult] = {}
    attempts = tool_count = submissions = 0
    history_data = None
    stage = "history" if revision else "search"
    # Private to this invocation; no global cache, persistence or cross-run lookup.
    drafts: dict[str, WorkoutPlan] = {}
    validated_drafts: set[str] = set()
    logger.info("agent_start prompt=%s", prompt_version)

    def stamp(plan: WorkoutPlan) -> WorkoutPlan:
        # No model-controlled DB identity, timestamps or provenance.
        return plan.model_copy(update={"id": plan_id, "created_at": created_at,
                                       "generated_by": "llm_agent"})

    def assess(value: object) -> tuple[WorkoutPlan | None, PlanValidationResult]:
        nonlocal attempts
        try:
            plan = stamp(WorkoutPlan.model_validate(value))
            fingerprint = json.dumps(plan.model_dump(mode="json", exclude={"id", "created_at"}), sort_keys=True)
        except ValidationError:
            plan = None
            fingerprint = json.dumps(value, sort_keys=True)
        digest = hashlib.sha256(fingerprint.encode()).hexdigest()
        if digest not in reviewed:
            if attempts >= MAX_PLAN_ATTEMPTS:
                raise _failure("agent_attempt_limit", 422)
            attempts += 1
        # Always run validation again, including when the model already used the
        # validator tool with the identical draft. Never trust its claimed result.
        checked = (validate_workout_plan(plan, profile, catalog, avoid_movement_tags=avoid_movement_tags)
                   if plan is not None else PlanValidationResult(False, (PlanIssue("invalid_plan_schema", "plan"),)))
        reviewed[digest] = checked
        logger.info("agent_validation valid=%s attempt=%d", checked.valid, attempts)
        if not checked.valid and attempts >= MAX_PLAN_ATTEMPTS:
            raise _failure("agent_attempt_limit", 422)
        return plan, checked

    def resolve(draft_id: str | None) -> WorkoutPlan:
        if draft_id not in drafts:
            raise _failure("agent_invalid_draft_id", 422)
        return drafts[draft_id].model_copy(deep=True)

    def execute(name: str, arguments: Arguments) -> dict:
        nonlocal history_data, stage
        if name == "get_workout_progress":
            history_data = revision.get_progress()
            stage = "search"  # The model can also return a keep decision here.
            return history_data
        if revision and history_data is None:
            raise _failure("agent_history_required", 422)
        if name == "search_exercises":
            items = search_exercises(catalog, location=profile.location, level=profile.level,
                                     equipment=profile.equipment, goal=profile.goal,
                                     avoid_movement_tags=avoid_movement_tags,
                                     muscle_groups=arguments.muscle_groups, limit=50)
            items = diverse_candidates(items, min(arguments.limit, candidate_limit))
            if len(items) < 3:
                raise _failure("insufficient_exercises", 422)
            stage = "schedule"
            issued_ids.update(item.id for item in items)
            # Eligibility is already enforced server-side. Only facts needed to
            # choose a diverse subset are sent; names/instructions/equipment and
            # repeated level facts do not need to consume model tokens.
            return {"items": [{"id": item.id, "muscle_groups": list(item.muscle_groups),
                               "exercise_type": item.exercise_type}
                              for item in items]}
        if name == "create_workout_schedule":
            ids = arguments.candidate_ids
            if len(ids) != len(set(ids)) or not set(ids) <= issued_ids:
                raise _failure("agent_invalid_tool_request")
            subset = tuple(item for item in catalog if item.id in ids)
            try:
                plan = create_workout_schedule(profile, subset, avoid_movement_tags=avoid_movement_tags)
            except PlanGenerationError:
                return {"error": {"code": "insufficient_exercises"}}
            if len(drafts) >= MAX_PLAN_ATTEMPTS:
                raise _failure("agent_attempt_limit", 422)
            draft_id = "draft_" + uuid4().hex
            drafts[draft_id] = stamp(plan).model_copy(deep=True)
            stage = "validate"
            return {"draft_id": draft_id, "summary": plan_summary(plan)}
        # Only a validated allowlisted name can reach this branch.
        draft = resolve(arguments.draft_id)
        _, checked = assess(draft.model_dump(mode="json"))
        if checked.valid:
            validated_drafts.add(arguments.draft_id)
        stage = "final" if checked.valid else "schedule"
        return {"valid": True} if checked.valid else {
            "valid": False, "errors": sorted({issue.code for issue in checked.errors})[:8]}

    for model_count in range(1, MAX_MODEL_CALLS + 1):
        remaining = MAX_AGENT_SECONDS - (monotonic() - started)
        if remaining <= 0:
            raise _failure("agent_timeout", 504)
        logger.info("agent_request call=%d forwarded_tool_results=%d", model_count,
                    sum(message["role"] == "tool" for message in messages))
        active_names = {"history": {"get_workout_progress"},
                        "search": {"search_exercises"},
                        "schedule": {"create_workout_schedule"},
                        "validate": {"validate_workout_plan"}, "final": set()}[stage]
        active_schemas = tool_schemas(revision is not None, allowed_names=active_names,
                                     candidate_limit=candidate_limit)
        reply = client.complete(messages=messages, tools=active_schemas, timeout=min(timeout_seconds, remaining))
        if monotonic() - started > MAX_AGENT_SECONDS:
            raise _failure("agent_timeout", 504)
        if not isinstance(reply, dict):
            raise _failure("groq_invalid_response")
        raw_calls = reply.get("tool_calls")
        if raw_calls:
            if not isinstance(raw_calls, list):
                raise _failure("agent_invalid_tool_request")
            if tool_count + len(raw_calls) > MAX_TOOL_CALLS:
                raise _failure("agent_tool_limit")
            # Validate the envelope before appending anything to the conversation.
            try:
                calls = [ToolCall.model_validate(raw) for raw in raw_calls]
            except ValidationError:
                raise _failure("agent_invalid_tool_request") from None
            messages.append({"role": "assistant", "content": None,
                             "tool_calls": [call.model_dump() for call in calls]})
            for call in calls:  # Intentionally sequential, even for a batch response.
                tool_count += 1
                name = call.function.name
                if name not in active_names or call.id in call_ids:
                    raise _failure("agent_invalid_tool_request")
                call_ids.add(call.id)
                try:
                    raw_arguments = json.loads(call.function.arguments)
                    arguments = arguments_by_name[name].model_validate(raw_arguments)
                except (ValueError, TypeError):
                    raise _failure("agent_invalid_tool_request") from None
                logger.info("agent_tool name=%s count=%d attempt=%d", name, tool_count, attempts)
                result = execute(name, arguments)
                logger.info("agent_tool_executed name=%s", name)
                completed_tools.add(name)
                messages.append({"role": "tool", "tool_call_id": call.id,
                                 "content": compact_json(result)})
            continue

        submissions += 1
        content = reply.get("content")
        try:
            value = json.loads(content) if isinstance(content, str) and len(content) <= 64_000 else None
        except ValueError:
            value = None
        if revision:
            try:
                decision = RevisionAnswer.model_validate(value)
            except ValidationError:
                raise _failure("agent_invalid_revision", 422) from None
            if history_data is None or decision.history_token != history_data["history_token"]:
                raise _failure("agent_history_required", 422)
            if decision.decision == "keep":
                if decision.draft_id is not None:
                    raise _failure("agent_invalid_revision", 422)
                logger.info("agent_revision_decision decision=keep")
                return AgentRevisionDecision(decision="keep", history_token=decision.history_token)
            draft_id = decision.draft_id
        else:
            try:
                draft_id = PlanAnswer.model_validate(value).draft_id
            except ValidationError:
                raise _failure("agent_invalid_answer", 422) from None
        draft = resolve(draft_id)
        plan, checked = assess(draft.model_dump(mode="json"))
        if checked.valid and draft_id in validated_drafts and completed_tools == set(arguments_by_name):
            logger.info("agent_complete models=%d tools=%d attempts=%d prompt=%s",
                        model_count, tool_count, attempts, prompt_version)
            return AgentRevisionDecision(decision="revise", history_token=decision.history_token, plan=plan) if revision else plan
        if submissions >= MAX_PLAN_ATTEMPTS:
            raise _failure("agent_attempt_limit", 422)
        # Do not echo freeform model text, invalid inputs, or reasoning.
        logger.info("agent_repair submission=%d attempt=%d", submissions, attempts)
        messages.append({"role": "assistant", "content": "{}"})
        remaining_tools = set(arguments_by_name) - completed_tools
        repair_codes = [issue.code for issue in checked.errors]
        if not checked.valid:
            stage = "schedule"
        elif draft_id not in validated_drafts:
            stage = "validate"
            remaining_tools.add("validate_workout_plan")
            repair_codes.append("draft_not_validated")
        messages.append({"role": "user", "content": compact_json({
            "repair_required": True,
            "errors": repair_codes,
            "required_tools_remaining": sorted(remaining_tools),
        })})
    raise _failure("agent_model_limit")


# ---------------------------------------------------------------------------
# Weekly generation: one model request. The server searches before it and
# validates after it, so neither step costs another rate-limited model call.
# ---------------------------------------------------------------------------

GENERATION_PROMPT_VERSION = "workout-agent-v4"
GENERATION_PROMPT_PATH = PROMPT_PATH.with_name("workout_agent_v4.txt")
MAX_DISTINCT_SESSIONS = 3  # Longer weeks rotate A/B/C; keeps output inside the limit.
_SHAPE = {15: (3, 2), 30: (4, 3), 45: (5, 3), 60: (6, 4)}  # minutes: exercises, sets


class Lenient(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)


class SessionExercise(Lenient):
    id: str = Field(max_length=80)
    sets: int = Field(ge=1, le=6)
    amount: int = Field(ge=1, le=600, description="Repetitions for strength; seconds for cardio/mobility.")
    rest: int = Field(ge=0, le=300, description="Rest seconds.")


class Session(Lenient):
    focus: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    exercises: list[SessionExercise] = Field(min_length=3, max_length=6)


class WeeklyProgram(Lenient):
    sessions: list[Session] = Field(min_length=1, max_length=MAX_DISTINCT_SESSIONS)
    ai_summary: str = Field(min_length=1)
    personalization_reasons: list[str] = Field(min_length=1, max_length=8)


def weekly_tool(candidate_ids: list[str], sessions: int) -> list[dict]:
    parameters = WeeklyProgram.model_json_schema()
    parameters["$defs"]["SessionExercise"]["properties"]["id"]["enum"] = candidate_ids
    parameters["properties"]["sessions"].update(minItems=sessions, maxItems=sessions)
    return [{"type": "function", "function": {
        "name": "create_workout_schedule",
        "description": "Submit the weekly program. The server validates every exercise.",
        "parameters": parameters}}]


def select_candidates(eligible: list[Exercise], preferences: dict, goal: str,
                      limit: int, seed: int) -> list[Exercise]:
    """Vary ties between runs and give stated preferences two thirds of the slots."""
    pool = list(eligible)
    random.Random(seed).shuffle(pool)
    pool.sort(key=lambda item: -_goal_score(item, goal))
    muscles = set(preferences["preferred_muscle_groups"])
    types = set(preferences["preferred_exercise_types"])
    wanted = [item for item in pool if muscles & set(item.muscle_groups)
              or (not muscles and item.exercise_type in types)]
    chosen = diverse_candidates(wanted, math.ceil(limit * 2 / 3))
    return chosen + diverse_candidates([item for item in pool if item not in chosen], limit - len(chosen))


def _fit_duration(exercises: list[PlannedExercise], minutes: int) -> list[PlannedExercise]:
    """Only ever reduces workload: sets, then trailing exercises, then reps/seconds."""
    while exercises and _estimated_seconds(exercises) > minutes * 60:
        widest = max(exercises, key=lambda item: item.sets)
        if widest.sets > 2:
            widest.sets -= 1
        elif len(exercises) > 3:
            exercises.pop()
        elif widest.sets > 1:
            widest.sets -= 1
        elif _movement_seconds(longest := max(exercises, key=_movement_seconds)) > 30:
            if longest.repetitions is not None:
                longest.repetitions -= 1
            else:
                longest.duration_seconds -= 1
        else:
            break  # The validator rejects what cannot be fitted.
    return exercises


def _build_plan(program: WeeklyProgram, profile: ProfileInput, allowed: dict[str, Exercise],
                avoided: list[str]) -> tuple[WorkoutPlan | None, list[str]]:
    errors = []
    for session in program.sessions:
        ids = [item.id for item in session.exercises]
        if not set(ids) <= set(allowed):
            errors.append("unknown_exercise")
        if len(ids) != len(set(ids)):
            errors.append("duplicate_exercise")
    if errors:
        return None, sorted(set(errors))
    days = []
    for index, name in enumerate(day for day in WEEKDAYS if day in profile.days):
        session = program.sessions[index % len(program.sessions)]
        exercises = []
        for order, item in enumerate(session.exercises, 1):
            timed = allowed[item.id].exercise_type != "strength"
            exercises.append(PlannedExercise(
                exercise_id=item.id, order=order, sets=item.sets, rest_seconds=item.rest,
                repetitions=None if timed else min(item.amount, 100),
                duration_seconds=max(item.amount, 5) if timed else None))
        exercises = _fit_duration(exercises, profile.duration_minutes)
        days.append(WorkoutDay(day=name, focus=session.focus[:100], reason=session.reason[:300],
                               warmup_seconds=WARMUP_SECONDS, cooldown_seconds=COOLDOWN_SECONDS,
                               exercises=exercises, estimated_total_seconds=_estimated_seconds(exercises)))
    return WorkoutPlan(id=str(uuid4()), created_at=datetime.now(timezone.utc), goal=profile.goal,
                       generated_by="llm_agent", avoid_movement_tags=list(avoided),
                       ai_summary=program.ai_summary[:500],
                       personalization_reasons=[x[:200] for x in program.personalization_reasons],
                       days=days), []


def generate_weekly_plan(profile: ProfileInput, catalog: tuple[Exercise, ...], *,
                         avoid_movement_tags: list[str], client: GroqClient,
                         timeout_seconds: float) -> WorkoutPlan:
    started = monotonic()
    logger.info("agent_start prompt=%s", GENERATION_PROMPT_VERSION)
    context = {**model_context(profile, avoid_movement_tags),
               "variation_hint": random.randint(1, 10_000)}
    avoided = context["avoid_movement_tags"]
    eligible = search_exercises(catalog, location=profile.location, level=profile.level,
                                equipment=profile.equipment, goal=profile.goal,
                                avoid_movement_tags=avoided, limit=None)
    if len(eligible) < 3:
        raise _failure("insufficient_exercises", 422)
    limit = getattr(getattr(client, "settings", None), "groq_candidate_limit", 12)
    candidates = select_candidates(eligible, context, profile.goal, limit, context["variation_hint"])
    allowed = {item.id: item for item in candidates}
    logger.info("agent_tool_executed name=search_exercises eligible=%d sent=%d", len(eligible), len(candidates))
    sessions = min(MAX_DISTINCT_SESSIONS, len(profile.days))
    count, sets = _SHAPE[profile.duration_minutes]
    request = {"planning_data": context, "sessions_required": sessions,
               "suggested_exercises_per_session": min(count, len(candidates)), "suggested_sets": sets,
               "candidates": [{"id": item.id, "muscles": list(item.muscle_groups),
                               "type": item.exercise_type} for item in candidates]}
    base = [{"role": "system", "content": GENERATION_PROMPT_PATH.read_text(encoding="utf-8")},
            {"role": "user", "content": compact_json(request)}]
    tools = weekly_tool(list(allowed), sessions)
    messages = base
    preferred = set(context["preferred_muscle_groups"])
    preferred_pool = sum(bool(preferred & set(item.muscle_groups)) for item in candidates)

    for attempt in range(1, MAX_PLAN_ATTEMPTS + 1):
        remaining = MAX_AGENT_SECONDS - (monotonic() - started)
        if remaining <= 0:
            raise _failure("agent_timeout", 504)
        logger.info("agent_request call=%d", attempt)
        try:
            reply = client.complete(messages=messages, tools=tools, timeout=min(timeout_seconds, remaining))
        except APIError as exc:
            repairable = {"groq_tool_use_failed": "invalid_tool_call",
                          "groq_output_truncated": "output_too_long"}
            if exc.code not in repairable or attempt == MAX_PLAN_ATTEMPTS:
                raise
            errors = [repairable[exc.code]]
        else:
            calls = reply.get("tool_calls") if isinstance(reply, dict) else None
            try:
                call = ToolCall.model_validate(calls[0])
                if len(calls) != 1 or call.function.name != "create_workout_schedule":
                    raise ValueError
                arguments = json.loads(call.function.arguments)
                if not isinstance(arguments, dict):
                    raise ValueError
            except (ValueError, TypeError, KeyError, IndexError):
                raise _failure("agent_invalid_tool_request") from None
            plan, errors = None, ["invalid_arguments"]
            try:
                program = WeeklyProgram.model_validate(arguments)
                if len(program.sessions) != sessions:
                    errors = ["wrong_session_count"]
                else:
                    plan, errors = _build_plan(program, profile, allowed, avoided)
            except ValidationError:
                pass
            if plan is not None:
                checked = validate_workout_plan(plan, profile, catalog, avoid_movement_tags=avoided)
                errors = sorted({issue.code for issue in checked.errors})[:8]
                underused = preferred_pool and any(
                    sum(bool(preferred & set(allowed[item.exercise_id].muscle_groups)) for item in day.exercises)
                    < min(math.ceil(len(day.exercises) / 2), preferred_pool) for day in plan.days)
                # A preference earns one repair; it never blocks a safe plan.
                if checked.valid and underused and attempt == 1:
                    errors = ["preferred_muscles_underused"]
        logger.info("agent_validation valid=%s attempt=%d errors=%s", not errors, attempt, ",".join(errors))
        if not errors:
            logger.info("agent_complete models=%d prompt=%s", attempt, GENERATION_PROMPT_VERSION)
            return plan
        instruction = "Call the tool again with these fixed."
        if errors == ["output_too_long"]:
            instruction = "Call the tool again with one exercise less per session (minimum 3) and shorter texts."
        messages = [*base, {"role": "user", "content": compact_json(
            {"previous_submission_rejected": errors, "instruction": instruction})}]
    raise _failure("agent_attempt_limit", 422)
