import re
import unicodedata
from datetime import date, datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

Goal = Literal["lose_weight", "build_muscle", "gain_strength", "endurance", "flexibility", "general_fitness"]
Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
Equipment = Literal["none", "dumbbell", "resistance_band", "mat", "kettlebell", "pull_up_bar", "bench", "jump_rope", "gym"]


BodyArea = Literal["knee", "lower_back", "shoulder", "wrist", "ankle", "neck", "elbow", "hip"]
HealthCondition = Literal["heart", "blood_pressure", "pregnancy"]


class APIModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", populate_by_name=False)


class ProfileInput(APIModel):
    name: Annotated[str, Field(min_length=1, max_length=100)]
    birth_date: date
    height_cm: Annotated[float, Field(ge=100, le=250, strict=True, allow_inf_nan=False)]
    weight_kg: Annotated[float, Field(ge=30, le=300, strict=True, allow_inf_nan=False)]
    goal: Goal
    additional_goals: Annotated[list[Goal], Field(max_length=5)]
    level: Literal["beginner", "intermediate", "advanced"]
    days: Annotated[list[Weekday], Field(min_length=1, max_length=7)]
    duration_minutes: Literal[15, 30, 45, 60]
    location: Literal["home", "gym"]
    equipment: Annotated[list[Equipment], Field(min_length=1, max_length=8)]
    notes: Annotated[str, Field(max_length=1000)] = ""
    # Optional with defaults so profiles saved before these questions stay valid.
    injury_areas: Annotated[list[BodyArea], Field(max_length=8)] = []
    health_conditions: Annotated[list[HealthCondition], Field(max_length=3)] = []

    @field_validator("injury_areas", "health_conditions")
    @classmethod
    def distinct_health_answers(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("Entries must be distinct")
        return value

    @field_validator("name")
    @classmethod
    def valid_name(cls, value):
        value = re.sub(r" +", " ", unicodedata.normalize("NFC", value).strip())
        parts = re.split(r"[ '\u2019-]", value)
        if not all(parts) or not unicodedata.category(value[0]).startswith("L"):
            raise ValueError("Invalid name")
        if any(not all(unicodedata.category(c)[0] in ("L", "M") for c in part) for part in parts):
            raise ValueError("Invalid name")
        return value

    @field_validator("birth_date", mode="before")
    @classmethod
    def iso_date_only(cls, value):
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("Use an ISO calendar date")
        return value

    @field_validator("birth_date")
    @classmethod
    def adult_only(cls, value):
        today = datetime.now(timezone.utc).date()
        age = today.year - value.year - ((today.month, today.day) < (value.month, value.day))
        if not 18 <= age <= 100:
            raise ValueError("Demo scope is adults aged 18 to 100")
        return value

    @field_validator("additional_goals")
    @classmethod
    def distinct_goals(cls, value, info):
        if len(value) != len(set(value)) or info.data.get("goal") in value:
            raise ValueError("Goals must be distinct")
        return value

    @field_validator("days")
    @classmethod
    def distinct_days(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("Days must be distinct")
        return value

    @field_validator("duration_minutes", mode="before")
    @classmethod
    def integer_duration(cls, value):
        if type(value) is not int:
            raise ValueError("Duration must be an integer")
        return value

    @field_validator("equipment")
    @classmethod
    def valid_equipment(cls, value, info):
        if len(value) != len(set(value)):
            raise ValueError("Equipment must be distinct")
        if info.data.get("location") == "gym" and value != ["gym"]:
            raise ValueError("Gym requires the gym marker only")
        if info.data.get("location") == "home" and ("gym" in value or ("none" in value and len(value) > 1)):
            raise ValueError("Conflicting home equipment")
        return value


class ProfileResponse(APIModel):
    profile: ProfileInput
    updated_at: datetime


class SessionResponse(APIModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: datetime


class ErrorField(APIModel):
    field: str
    code: str


class ErrorDetails(APIModel):
    code: str
    message: str
    fields: list[ErrorField]


class ErrorResponse(APIModel):
    error: ErrorDetails
