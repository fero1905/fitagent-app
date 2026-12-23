"""Validated, immutable catalog and deterministic search shared by HTTP and future tools."""

import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

CATALOG_PATH = Path(__file__).resolve().parents[1] / "data" / "exercises.json"

Difficulty = Literal["beginner", "intermediate", "advanced"]
Location = Literal["home", "gym"]
Equipment = Literal["dumbbell", "resistance_band", "mat", "kettlebell", "pull_up_bar", "bench", "jump_rope"]
SearchEquipment = Equipment | Literal["none", "gym"]
Goal = Literal["lose_weight", "build_muscle", "gain_strength", "endurance", "flexibility", "general_fitness"]
ExerciseType = Literal["strength", "cardio", "mobility"]
MuscleGroup = Literal["quadriceps", "hamstrings", "glutes", "calves", "chest", "back", "shoulders", "biceps", "triceps", "core", "hips"]
MovementTag = Literal["squat", "lunge", "hip_hinge", "hip_extension", "push", "pull", "knee_flexion", "knee_extension", "calf_raise", "rotation", "anti_rotation", "brace", "carry", "jump", "step", "march", "stretch", "balance"]


class Exercise(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$", min_length=3, max_length=80)
    name_tr: str = Field(min_length=2, max_length=100)
    name_en: str = Field(min_length=2, max_length=100)
    muscle_groups: tuple[MuscleGroup, ...] = Field(min_length=1)
    difficulty: Difficulty
    required_equipment: tuple[Equipment, ...]
    locations: tuple[Location, ...] = Field(min_length=1)
    exercise_type: ExerciseType
    movement_tags: tuple[MovementTag, ...] = Field(min_length=1)
    instructions_tr: str = Field(min_length=12, max_length=300)
    instructions_en: str = Field(min_length=12, max_length=300)

    @field_validator("name_tr", "name_en", "instructions_tr", "instructions_en")
    @classmethod
    def no_blank_text(cls, value: str) -> str:
        if not value.strip() or value != value.strip():
            raise ValueError("Text must not be blank or padded")
        return value

    @field_validator("muscle_groups", "required_equipment", "locations", "movement_tags")
    @classmethod
    def unique_items(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if len(value) != len(set(value)):
            raise ValueError("List entries must be unique")
        return value


CATALOG_ADAPTER = TypeAdapter(list[Exercise])

# Conservative Turkish/English free-note interpretation. Hard filters are
# deterministic. Raw note text is never sent to the model.
# Stems include Turkish sound changes (omuz -> omzum, bilek -> bileğim).
# Movement tags that load each body area. Used for both the profile checkboxes,
# pain reported after a workout, and the free note.
AREA_TAGS: dict[str, tuple[str, ...]] = {
    "knee": ("squat", "lunge", "knee_flexion", "knee_extension", "jump", "step"),
    "lower_back": ("hip_hinge", "rotation", "brace", "carry"),
    "shoulder": ("push", "pull", "carry"),
    "wrist": ("push", "pull", "carry"),
    "ankle": ("squat", "lunge", "calf_raise", "jump", "step", "march", "balance"),
    "neck": ("push", "pull", "carry", "brace", "rotation", "jump"),
    "elbow": ("push", "pull", "carry"),
    "hip": ("squat", "lunge", "hip_hinge", "hip_extension", "jump", "step", "march", "balance", "rotation"),
}
_NOTE_AREA_RULES = (
    (r"\bdiz|knee", "knee"),
    (r"\bbel(?!ki|ir|ge|l)|lower back|lumbar", "lower_back"),
    (r"\bomuz|\bomz|shoulder", "shoulder"),
    # "ayak bileği" is the ankle, not the wrist.
    (r"(?<!ayak )\bbile[kğ]|\bel ve ayak bile|wrist", "wrist"),
    (r"ayak ?bile[kğ]|ankle", "ankle"),
    (r"\bboyun(?!ca)|\bboynu|\bneck", "neck"),  # "boyunca" means "throughout".
    (r"\bdirse|elbow", "elbow"),
    (r"kalça\w* (?:ağrı|sakat)|hip (?:pain|injur)", "hip"),
)
# Movements the user asks to leave out, independent of any body area.
_NOTE_MOVEMENT_RULES = (
    (r"z[ıi]plama|jump", ("jump",)),
    (r"\bhamle|lunge", ("lunge",)),
    (r"squat|çömel", ("squat",)),
)
# Conditions for which this demo must not write a plan at all.
_NOTE_HEALTH_RULES = (
    (r"kalp (?:rahatsız|hasta|kriz|yetmez|ameliyat|sorun|problem)|kalbim\w* (?:rahatsız|sorun|problem)|"
     r"heart (?:disease|condition|attack|problem)", "heart"),
    (r"tansiyon|blood pressure|hypertension", "blood_pressure"),
    (r"hamile|gebeyim|pregnan", "pregnancy"),
)
TAG_ORDER = ("squat", "lunge", "hip_hinge", "hip_extension", "push", "pull",
             "knee_flexion", "knee_extension", "calf_raise", "rotation",
             "anti_rotation", "brace", "carry", "jump", "step", "march",
             "stretch", "balance")
_NEGATION = r"istemi|istemem|yapam|olmasın|kaçın|zorlan|\bavoid|\bno\b|\bwithout\b|don'?t|can'?t"


def _normalize_note(note: str) -> str:
    import re
    import unicodedata
    value = unicodedata.normalize("NFKC", note or "").casefold().replace("\u0307", "")
    return re.sub(r"\s+", " ", value)


def _clauses(note: str) -> list[str]:
    import re
    return [part for part in re.split(r"[.!?;,\n]| ama | fakat | but ", _normalize_note(note)) if part.strip()]


def infer_note_preferences(note: str) -> dict[str, list[str]]:
    """Extract allowlisted training preferences without forwarding raw free text."""
    import re
    groups: list[str] = []
    types: list[str] = []
    for clause in _clauses(note):
        if re.search(_NEGATION, clause):
            continue  # "I do not want leg work" is not a preference for legs.
        if re.search(r"üst vücu|ust vucu|upper body|\bkol(?:um|u|lar\w*)?\b|biceps|triceps", clause):
            groups.extend(("chest", "back", "shoulders", "biceps", "triceps"))
        if re.search(r"alt vücu|alt vucu|lower body|\bbacak|\bbacağ|\bkalça|\bkalca", clause):
            groups.extend(("quadriceps", "hamstrings", "glutes", "calves", "hips"))
        if re.search(r"\bkarın|\bkarin|\bcore\b", clause):
            groups.append("core")
        if re.search(r"kardiyo|cardio|dayanıklılık|dayaniklilik", clause):
            types.append("cardio")
        if re.search(r"esneklik|mobilite|flexibility|stretch", clause):
            types.append("mobility")
        if re.search(r"kas gelişt|kas gelist|kuvvet|strength|hipertrofi", clause):
            types.append("strength")
    return {"preferred_muscle_groups": list(dict.fromkeys(groups)),
            "preferred_exercise_types": list(dict.fromkeys(types))}


def infer_note_areas(note: str) -> list[str]:
    import re
    normalized = _normalize_note(note)
    return [area for pattern, area in _NOTE_AREA_RULES if re.search(pattern, normalized)]


def infer_note_movement_tags(note: str) -> list[MovementTag]:
    """Infer conservative catalog tags; this is not medical assessment or diagnosis."""
    import re
    normalized = _normalize_note(note)
    found = {tag for area in infer_note_areas(note) for tag in AREA_TAGS[area]}
    for pattern, tags in _NOTE_MOVEMENT_RULES:
        if re.search(pattern, normalized):
            found.update(tags)
    return [tag for tag in TAG_ORDER if tag in found]


def area_movement_tags(areas: list[str]) -> list[MovementTag]:
    found = {tag for area in areas for tag in AREA_TAGS[area]}
    return [tag for tag in TAG_ORDER if tag in found]


def infer_note_health_conditions(note: str) -> list[str]:
    import re
    found = []
    for clause in _clauses(note):
        if re.search(r"\byok\b|\bdeğil|\bno\b|\bnot\b", clause):
            continue
        found.extend(name for pattern, name in _NOTE_HEALTH_RULES if re.search(pattern, clause))
    return list(dict.fromkeys(found))


def has_unrecognized_restriction(note: str) -> bool:
    """True when the note reports pain or injury that no rule can turn into a filter."""
    import re
    for clause in _clauses(note):
        if (re.search(r"sakat|ağrı|agri|ameliyat|fıtık|fıtığ|burk|kırık|kırıl|çatla|injur|\bpain|surgery|hurts?\b", clause)
                and not re.search(r"\byok\b|\bno (?:pain|injur)", clause)
                and not infer_note_movement_tags(clause)
                and not infer_note_health_conditions(clause)):
            return True
    return False


LEVEL_RANK = {"beginner": 0, "intermediate": 1, "advanced": 2}


class SearchCriteria(BaseModel):
    """Validate Python callers as strictly as REST callers."""

    model_config = ConfigDict(extra="forbid")
    location: Location | None = None
    level: Difficulty | None = None
    equipment: list[SearchEquipment] | None = None
    muscle_groups: list[MuscleGroup] | None = None
    avoid_movement_tags: list[MovementTag] | None = None
    goal: Goal | None = None
    limit: int = Field(default=20, ge=1, le=50)

    @field_validator("limit", mode="before")
    @classmethod
    def integer_limit(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("limit must be an integer")
        return value

    @model_validator(mode="after")
    def coherent_equipment(self):
        if self.equipment is not None:
            if len(self.equipment) != len(set(self.equipment)):
                raise ValueError("equipment entries must be unique")
            if ("none" in self.equipment or "gym" in self.equipment) and len(self.equipment) > 1:
                raise ValueError("none or gym cannot be combined with physical equipment")
        return self


def load_catalog(path: Path = CATALOG_PATH) -> tuple[Exercise, ...]:
    """Read and validate once at application startup; fail visibly on bad data."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        catalog = CATALOG_ADAPTER.validate_python(raw)
        if not 40 <= len(catalog) <= 100:
            raise ValueError(f"Expected 40–100 exercises, got {len(catalog)}")
        ids = [item.id for item in catalog]
        if len(ids) != len(set(ids)):
            raise ValueError("Exercise IDs must be unique")
        return tuple(catalog)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"Invalid exercise catalog at {path}: {exc}") from exc


def _goal_score(item: Exercise, goal: Goal | None) -> int:
    """A small preference score; it never changes eligibility."""
    if goal in ("lose_weight", "endurance"):
        return int(item.exercise_type == "cardio") * 2 + int("march" in item.movement_tags or "step" in item.movement_tags)
    if goal in ("build_muscle", "gain_strength"):
        return int(item.exercise_type == "strength") * 2 + int(
            "squat" in item.movement_tags or "hip_hinge" in item.movement_tags or "pull" in item.movement_tags
        )
    if goal == "flexibility":
        return int(item.exercise_type == "mobility") * 2 + int("stretch" in item.movement_tags)
    if goal == "general_fitness":
        return {"strength": 2, "cardio": 1, "mobility": 0}[item.exercise_type]
    return 0


def search_exercises(
    catalog: tuple[Exercise, ...],
    *,
    location: Location | None = None,
    level: Difficulty | None = None,
    equipment: list[SearchEquipment] | None = None,
    muscle_groups: list[MuscleGroup] | None = None,
    avoid_movement_tags: list[MovementTag] | None = None,
    goal: Goal | None = None,
    limit: int | None = 20,  # None: every eligible exercise (server-side planners).
) -> list[Exercise]:
    """Apply hard filters, then goal preference and stable ID tie-break.

    equipment=None means exploratory/unfiltered. []/['none']/['gym'] mean no
    demonstrated physical equipment. The profile's gym marker grants none.
    This function does not infer restrictions from free-text notes.
    """
    SearchCriteria(location=location, level=level, equipment=equipment,
                   muscle_groups=muscle_groups, avoid_movement_tags=avoid_movement_tags,
                   goal=goal, limit=50 if limit is None else limit)
    available = None if equipment is None else set(equipment) - {"none", "gym"}
    wanted_muscles = set(muscle_groups or ())
    avoided = set(avoid_movement_tags or ())

    eligible = [item for item in catalog
                if (location is None or location in item.locations)
                and (level is None or LEVEL_RANK[item.difficulty] <= LEVEL_RANK[level])
                and (available is None or set(item.required_equipment) <= available)
                and (not wanted_muscles or bool(wanted_muscles.intersection(item.muscle_groups)))
                and not avoided.intersection(item.movement_tags)]
    return sorted(eligible, key=lambda item: (-_goal_score(item, goal), item.id))[:limit]


def candidate_summaries(items: list[Exercise]) -> list[dict[str, object]]:
    """Compact, safe candidate facts for a future agent tool; no model call here."""
    return [{"id": item.id, "name_en": item.name_en, "muscle_groups": list(item.muscle_groups),
             "difficulty": item.difficulty, "required_equipment": list(item.required_equipment),
             "movement_tags": list(item.movement_tags)} for item in items]
