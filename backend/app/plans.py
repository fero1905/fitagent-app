"""Deterministic weekly drafts and an independent catalog/profile validator."""

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .exercises import Exercise, MovementTag, LEVEL_RANK, search_exercises
from .schemas import Goal, ProfileInput, Weekday

WEEKDAYS: tuple[Weekday, ...] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WARMUP_SECONDS = 180
COOLDOWN_SECONDS = 120
SECONDS_PER_REP = 4  # Estimate only, shared by planning and independent validation.


class PlanModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlanGenerationRequest(PlanModel):
    mode: Literal["rule_based", "groq"] = "rule_based"
    avoid_movement_tags: list[MovementTag] = Field(default_factory=list, max_length=18)

    @field_validator("avoid_movement_tags")
    @classmethod
    def unique_tags(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("Movement tags must be distinct")
        return value


class PlannedExercise(PlanModel):
    exercise_id: str
    order: int = Field(strict=True)
    sets: int = Field(strict=True)
    repetitions: int | None = Field(default=None, strict=True)
    duration_seconds: int | None = Field(default=None, strict=True)
    rest_seconds: int = Field(strict=True)


class WorkoutDay(PlanModel):
    day: str
    focus: str | None = Field(default=None, max_length=100)
    reason: str | None = Field(default=None, max_length=300)
    warmup_seconds: int = Field(strict=True)
    cooldown_seconds: int = Field(strict=True)
    exercises: list[PlannedExercise]
    estimated_total_seconds: int = Field(strict=True)


class WorkoutPlan(PlanModel):
    id: str
    created_at: datetime
    goal: Goal
    generated_by: Literal["rule_based", "llm_agent"]
    avoid_movement_tags: list[MovementTag] = Field(default_factory=list)
    ai_summary: str | None = Field(default=None, max_length=500)
    personalization_reasons: list[str] = Field(default_factory=list, max_length=8)
    protected_areas: list[str] = Field(default_factory=list, max_length=8)
    days: list[WorkoutDay]


@dataclass(frozen=True)
class PlanIssue:
    code: str
    field: str


@dataclass(frozen=True)
class PlanValidationResult:
    valid: bool
    errors: tuple[PlanIssue, ...]


class PlanGenerationError(Exception):
    def __init__(self, code: str):
        self.code = code


def _movement_seconds(item: PlannedExercise) -> int:
    return item.duration_seconds if item.duration_seconds is not None else item.repetitions * SECONDS_PER_REP


def _estimated_seconds(exercises: list[PlannedExercise]) -> int:
    total = WARMUP_SECONDS + COOLDOWN_SECONDS
    for index, item in enumerate(exercises):
        # Rest is after each set, including the transition to the next exercise;
        # the final set of the day has no following rest.
        rest_count = item.sets - (index == len(exercises) - 1)
        total += item.sets * _movement_seconds(item) + rest_count * item.rest_seconds
    return total


def _prescription(exercise: Exercise, duration_minutes: int, order: int) -> PlannedExercise:
    if exercise.exercise_type == "mobility":
        return PlannedExercise(exercise_id=exercise.id, order=order, sets=2,
                               duration_seconds=45, rest_seconds=15)
    sets = 2 if duration_minutes == 15 else 3 if duration_minutes == 30 else 4
    if exercise.exercise_type == "cardio":
        return PlannedExercise(exercise_id=exercise.id, order=order, sets=sets,
                               duration_seconds=60, rest_seconds=30)
    return PlannedExercise(exercise_id=exercise.id, order=order, sets=sets,
                           repetitions=10, rest_seconds=45)


def create_workout_schedule(
    profile: ProfileInput,
    catalog: tuple[Exercise, ...],
    *,
    avoid_movement_tags: list[MovementTag] | None = None,
) -> WorkoutPlan:
    """Use the shared hard-filter search, then fill each chosen day reproducibly."""
    avoided = avoid_movement_tags or []
    candidates = search_exercises(catalog, location=profile.location, level=profile.level,
                                  equipment=profile.equipment, avoid_movement_tags=avoided,
                                  goal=profile.goal, limit=None)
    if len(candidates) < 3:
        raise PlanGenerationError("insufficient_exercises")

    days: list[WorkoutDay] = []
    for day_index, day_name in enumerate(day for day in WEEKDAYS if day in profile.days):
        chosen: list[PlannedExercise] = []
        used_ids: set[str] = set()
        primary_groups: set[str] = set()
        # Search order already encodes goal preference. Rotate ties/choices across
        # days, and prefer a new primary muscle group within each day.
        rotated = candidates[day_index * 3 % len(candidates):] + candidates[:day_index * 3 % len(candidates)]
        while len(chosen) < 10:
            fit: list[tuple[int, int, Exercise, PlannedExercise]] = []
            for rank, exercise in enumerate(rotated):
                if exercise.id in used_ids:
                    continue
                item = _prescription(exercise, profile.duration_minutes, len(chosen) + 1)
                if _estimated_seconds(chosen + [item]) <= profile.duration_minutes * 60:
                    fit.append((int(exercise.muscle_groups[0] in primary_groups), rank, exercise, item))
            if not fit:
                break
            _, _, exercise, item = min(fit, key=lambda entry: (entry[0], entry[1]))
            chosen.append(item)
            used_ids.add(exercise.id)
            primary_groups.add(exercise.muscle_groups[0])
        if len(chosen) < 3:
            raise PlanGenerationError("insufficient_exercises")
        days.append(WorkoutDay(day=day_name, warmup_seconds=WARMUP_SECONDS,
                               cooldown_seconds=COOLDOWN_SECONDS, exercises=chosen,
                               estimated_total_seconds=_estimated_seconds(chosen)))
    return WorkoutPlan(id=str(uuid4()), created_at=datetime.now(timezone.utc), goal=profile.goal,
                       generated_by="rule_based", avoid_movement_tags=list(avoided), days=days)


def validate_workout_plan(
    plan: WorkoutPlan | dict,
    profile: ProfileInput,
    catalog: tuple[Exercise, ...],
    *,
    avoid_movement_tags: list[MovementTag] | None = None,
) -> PlanValidationResult:
    """Check a draft without relying on the planner's candidate list or total."""
    try:
        draft = WorkoutPlan.model_validate(plan)
    except ValidationError as exc:
        return PlanValidationResult(False, tuple(PlanIssue("invalid_plan_schema", ".".join(map(str, error["loc"])))
                                                 for error in exc.errors()))

    errors: list[PlanIssue] = []
    def add(code: str, field: str):
        errors.append(PlanIssue(code, field))

    if draft.goal != profile.goal:
        add("goal_mismatch", "goal")
    if draft.generated_by not in ("rule_based", "llm_agent"):
        add("invalid_generation_method", "generated_by")
    expected_avoids = set(avoid_movement_tags or [])
    if set(draft.avoid_movement_tags) != expected_avoids or len(draft.avoid_movement_tags) != len(expected_avoids):
        add("movement_constraints_mismatch", "avoid_movement_tags")
    catalog_by_id = {exercise.id: exercise for exercise in catalog}
    selected = set(profile.days)
    actual = [day.day for day in draft.days]
    if len(actual) != len(set(actual)):
        add("duplicate_day", "days")
    for missing in sorted(selected - set(actual)):
        add("missing_day", f"days.{missing}")
    for extra in sorted(set(actual) - selected):
        add("unexpected_day", f"days.{extra}")

    available = set(profile.equipment) - {"none", "gym"}
    for day_index, day in enumerate(draft.days):
        prefix = f"days.{day_index}"
        if not 60 <= day.warmup_seconds <= 900:
            add("invalid_warmup", f"{prefix}.warmup_seconds")
        if not 60 <= day.cooldown_seconds <= 900:
            add("invalid_cooldown", f"{prefix}.cooldown_seconds")
        if not day.exercises:
            add("empty_day", f"{prefix}.exercises")
        if [item.order for item in day.exercises] != list(range(1, len(day.exercises) + 1)):
            add("invalid_exercise_order", f"{prefix}.exercises")
        ids = [item.exercise_id for item in day.exercises]
        if len(ids) != len(set(ids)):
            add("duplicate_exercise", f"{prefix}.exercises")

        calculated = day.warmup_seconds + day.cooldown_seconds
        for item_index, item in enumerate(day.exercises):
            field = f"{prefix}.exercises.{item_index}"
            exercise = catalog_by_id.get(item.exercise_id)
            if exercise is None:
                add("unknown_exercise", f"{field}.exercise_id")
            else:
                if profile.location not in exercise.locations:
                    add("location_mismatch", f"{field}.exercise_id")
                if LEVEL_RANK[exercise.difficulty] > LEVEL_RANK[profile.level]:
                    add("level_mismatch", f"{field}.exercise_id")
                if not set(exercise.required_equipment) <= available:
                    add("equipment_mismatch", f"{field}.exercise_id")
                if expected_avoids.intersection(exercise.movement_tags):
                    add("avoided_movement", f"{field}.exercise_id")
            if not 1 <= item.sets <= 6:
                add("invalid_sets", f"{field}.sets")
            if (item.repetitions is None) == (item.duration_seconds is None):
                add("invalid_prescription", field)
            if item.repetitions is not None and not 1 <= item.repetitions <= 100:
                add("invalid_repetitions", f"{field}.repetitions")
            if item.duration_seconds is not None and not 5 <= item.duration_seconds <= 600:
                add("invalid_duration", f"{field}.duration_seconds")
            if not 0 <= item.rest_seconds <= 300:
                add("invalid_rest", f"{field}.rest_seconds")
            if (1 <= item.sets <= 6 and
                ((item.repetitions is not None and 1 <= item.repetitions <= 100) or
                 (item.duration_seconds is not None and 5 <= item.duration_seconds <= 600)) and
                0 <= item.rest_seconds <= 300):
                movement = (item.repetitions * SECONDS_PER_REP if item.repetitions is not None
                            else item.duration_seconds)
                rest_count = item.sets - (item_index == len(day.exercises) - 1)
                calculated += item.sets * movement + rest_count * item.rest_seconds
        if day.estimated_total_seconds != calculated:
            add("duration_mismatch", f"{prefix}.estimated_total_seconds")
        if calculated > profile.duration_minutes * 60:
            add("duration_exceeded", prefix)
    return PlanValidationResult(not errors, tuple(errors))
