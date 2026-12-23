"""Single-request weekly generation and Groq limit handling. All HTTP is mocked."""

import json
import logging

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.config import Settings
from backend.app.exercises import (has_unrecognized_restriction, infer_note_movement_tags,
                                   infer_note_preferences, load_catalog)
from backend.app.groq_client import GroqClient, get_groq_client
from backend.app.main import create_app
from backend.app.models import WorkoutPlanRecord

NOTE = ("Dizimde sakatlık var. Zıplama, squat ve dizimi çok büken hareketleri istemiyorum. "
        "Daha çok üst vücut çalışmak istiyorum.")
KNEE = {"squat", "lunge", "knee_flexion", "knee_extension", "jump", "step"}
CATALOG = {item.id: item for item in load_catalog()}
OTPM = ("Request too large for model `qwen/qwen3.8-27b` in organization `org_x` on output tokens "
        "per minute (OTPM): Limit 1000, Requested 1308.")


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    waits = []
    monkeypatch.setattr("backend.app.groq_client.sleep", waits.append)
    return waits


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Settings(database_url=f"sqlite:///{tmp_path / 'g.sqlite3'}"))) as client:
        yield client


def headers(client, **changes):
    auth = {"Authorization": "Bearer " + client.post("/sessions").json()["accessToken"]}
    profile = dict(name="Private Name", birthDate="1990-04-15", heightCm=175.5, weightKg=72.5,
                   goal="build_muscle", additionalGoals=[], level="beginner",
                   days=["mon", "tue", "thu", "sat"], durationMinutes=30, location="home",
                   equipment=["none"], notes=NOTE) | changes
    assert client.put("/profile", headers=auth, json=profile).status_code == 200
    return auth


def program(request, sessions=None, ids=None, sets=3, amount=10):
    preferred = set(request["planning_data"]["preferred_muscle_groups"])
    ordered = sorted(request["candidates"], key=lambda c: not preferred & set(c["muscles"]))
    pool = ids or [c["id"] for c in ordered]
    return {"sessions": [{"focus": f"Seans {n}", "reason": "Üst vücut önceliği.",
                          "exercises": [{"id": i, "sets": sets, "amount": amount, "rest": 45}
                                        for i in pool[:4]]}
                         for n in range(sessions or request["sessions_required"])],
            "ai_summary": "Dize yük bindiren hareketler çıkarıldı.",
            "personalization_reasons": ["Üst vücut tercihi"]}


def tool_reply(arguments):
    return {"tool_calls": [{"id": "c1", "type": "function", "function": {
        "name": "create_workout_schedule", "arguments": json.dumps(arguments)}}]}


class Fake:
    def __init__(self, *builders):
        self.builders, self.requests, self.tools = builders or (program,), [], []

    def complete(self, *, messages, tools, timeout):
        self.requests.append(messages)
        self.tools.append(tools)
        builder = self.builders[min(len(self.requests), len(self.builders)) - 1]
        return tool_reply(builder(json.loads(messages[1]["content"])))


def generate(client, auth, fake, **body):
    client.app.dependency_overrides[get_groq_client] = lambda: fake
    return client.post("/plans/generate", headers=auth, json={"mode": "groq", **body})


def saved(client):
    with client.app.state.database.sessions() as db:
        return db.scalars(select(WorkoutPlanRecord)).all()


def test_one_request_returns_personalized_validated_plan(client):
    auth, fake = headers(client), Fake()
    response = generate(client, auth, fake)
    assert response.status_code == 201, response.text
    plan = response.json()
    assert len(fake.requests) == 1
    assert [day["day"] for day in plan["days"]] == ["mon", "tue", "thu", "sat"]
    assert [day["focus"] for day in plan["days"]] == ["Seans 0", "Seans 1", "Seans 2", "Seans 0"]
    assert plan["ai_summary"] and plan["personalization_reasons"]
    for day in plan["days"]:
        assert day["reason"] and day["estimated_total_seconds"] <= 1800
        for item in day["exercises"]:
            exercise = CATALOG[item["exercise_id"]]
            assert not KNEE & set(exercise.movement_tags) and not exercise.required_equipment
    sent = json.dumps(fake.requests, ensure_ascii=False)
    assert "Private Name" not in sent and "1990-04-15" not in sent and "sakatlık" not in sent
    assert client.get(f"/plans/{plan['id']}", headers=auth).json() == plan


@pytest.mark.parametrize("bad,error", [
    (lambda r: program(r, ids=["bodyweight_squat", "made_up_id", "cat_cow"]), "unknown_exercise"),
    (lambda r: program(r, ids=[r["candidates"][0]["id"]] * 3), "duplicate_exercise"),
    (lambda r: program(r, sessions=1), "wrong_session_count"),
    (lambda r: program(r, sets=99), "invalid_arguments"),
])
def test_invalid_submission_is_repaired_or_rejected(client, bad, error):
    auth, fake = headers(client), Fake(bad, program)
    assert generate(client, auth, fake).status_code == 201
    assert error in fake.requests[1][-1]["content"]
    fake = Fake(bad)
    response = generate(client, auth, fake)
    assert response.status_code == 422 and response.json()["error"]["code"] == "agent_attempt_limit"
    assert len(fake.requests) == 3 and len(saved(client)) == 1


def test_overlong_session_is_only_ever_reduced(client):
    auth = headers(client, durationMinutes=15)
    plan = generate(client, auth, Fake(lambda r: program(r, sets=6, amount=60))).json()
    assert all(day["estimated_total_seconds"] <= 900 for day in plan["days"])
    assert all(1 <= item["sets"] <= 6 for day in plan["days"] for item in day["exercises"])


def test_restrictions_leaving_too_few_exercises_fail_without_a_model_call(client):
    auth, fake = headers(client, notes=""), Fake()
    response = generate(client, auth, fake, avoid_movement_tags=[
        "squat", "lunge", "hip_hinge", "hip_extension", "push", "pull", "knee_flexion", "calf_raise",
        "rotation", "brace", "jump", "march", "stretch", "balance"])
    assert response.status_code == 422 and response.json()["error"]["code"] == "insufficient_exercises"
    assert fake.requests == [] and saved(client) == []


@pytest.mark.parametrize("mode", ["groq", "rule_based"])
def test_unrecognized_injury_is_not_silently_ignored(client, mode):
    auth = headers(client, notes="Çenemde sakatlık var.")
    response = client.post("/plans/generate", headers=auth, json={"mode": mode})
    assert response.json()["error"]["code"] == "unrecognized_restriction" and saved(client) == []


def test_note_interpretation():
    assert {"push", "pull"} <= set(infer_note_movement_tags("Omzum ağrıyor"))
    assert {"push", "carry"} <= set(infer_note_movement_tags("Bileğim hassas"))
    assert "squat" in infer_note_movement_tags("Squat istemiyorum")
    assert infer_note_movement_tags("Belki sabahları çalışırım") == []
    assert infer_note_preferences("Kolay olsun. Bacak çalışmak istemiyorum.")["preferred_muscle_groups"] == []
    assert not has_unrecognized_restriction("Herhangi bir sakatlığım yok.")


def mocked_groq(monkeypatch, responses, **settings):
    sent = []
    original = httpx.Client

    def handler(request):
        sent.append(json.loads(request.content))
        response = responses[min(len(sent), len(responses)) - 1]
        return response(sent[-1]) if callable(response) else response

    monkeypatch.setattr("backend.app.groq_client.httpx.Client",
                        lambda **kwargs: original(**kwargs, transport=httpx.MockTransport(handler)))
    return GroqClient(Settings(database_url="sqlite:///:memory:", groq_api_key="test-key",
                               groq_model="qwen/qwen3.8-27b", **settings)), sent


def ok(body):
    request = json.loads(body["messages"][1]["content"])
    return httpx.Response(200, json={"choices": [{"message": tool_reply(program(request))}]})


def limited(message, **kwargs):
    return httpx.Response(429, json={"error": {"code": "rate_limit_exceeded", "message": message}}, **kwargs)


def test_first_payload_fits_output_limit_even_with_old_env_budgets(client, monkeypatch):
    adapter, sent = mocked_groq(monkeypatch, [ok], groq_search_tokens=1024, groq_schedule_tokens=2048,
                                groq_validate_tokens=1024)
    assert generate(client, headers(client), adapter).status_code == 201
    assert sent[0]["max_completion_tokens"] == 900 and sent[0]["reasoning_effort"] == "none"
    assert sent[0]["tool_choice"]["function"]["name"] == "create_workout_schedule"
    assert len(json.dumps(sent[0], ensure_ascii=False)) < 9000  # input stays small


def test_otpm_request_too_large_is_diagnosed_and_shrunk_once(client, monkeypatch, caplog, no_sleep):
    caplog.set_level(logging.INFO, logger="fitagent.agent")
    adapter, sent = mocked_groq(monkeypatch, [limited(OTPM), ok], groq_max_output_tokens=1308)
    assert generate(client, headers(client), adapter).status_code == 201
    assert [body["max_completion_tokens"] for body in sent] == [1308, 950] and no_sleep == []
    assert "limit_type=otpm" in caplog.text and "limit=1000 used=None requested=1308" in caplog.text
    assert "org_x" not in caplog.text and "test-key" not in caplog.text


def test_retry_after_is_respected_then_succeeds(client, monkeypatch, no_sleep):
    adapter, sent = mocked_groq(monkeypatch, [limited("OTPM: Limit 1000, Used 900, Requested 300.",
                                                      headers={"retry-after": "4"}), ok])
    assert generate(client, headers(client), adapter).status_code == 201
    assert len(sent) == 2 and no_sleep == [4.25]


@pytest.mark.parametrize("message,header,code,calls", [
    ("tokens per minute (TPM) reached", {}, "groq_rate_limited", 3),
    ("tokens per minute (TPM) reached", {"retry-after": "600"}, "groq_rate_limited", 1),
    ("tokens per day (TPD) reached", {"retry-after": "4"}, "groq_daily_limit", 1),
    (OTPM.replace("Limit 1000", "Limit 100"), {}, "groq_request_too_large", 1),
])
def test_retries_are_bounded(client, monkeypatch, message, header, code, calls):
    adapter, sent = mocked_groq(monkeypatch, [limited(message, headers=header)])
    response = generate(client, headers(client), adapter)
    assert response.json()["error"]["code"] == code and len(sent) == calls and saved(client) == []
    if header.get("retry-after") == "600":
        assert response.headers["Retry-After"] == "600"


def test_timeout_is_not_retried(client, monkeypatch):
    def slow(_):
        raise httpx.ReadTimeout("private")
    adapter, sent = mocked_groq(monkeypatch, [slow])
    response = generate(client, headers(client), adapter)
    assert response.status_code == 504 and len(sent) == 1 and "private" not in response.text


def test_truncated_output_is_retried_with_a_shorter_request(client, monkeypatch):
    cut = httpx.Response(200, json={"choices": [{"finish_reason": "length", "message": {}}]})
    adapter, sent = mocked_groq(monkeypatch, [cut, ok])
    assert generate(client, headers(client), adapter).status_code == 201
    assert len(sent) == 2 and "output_too_long" in sent[1]["messages"][-1]["content"]


@pytest.mark.parametrize("note,banned", [
    ("Ayak bileğimde sakatlık var.", {"jumping_jack", "rope_basic_skip", "bodyweight_squat",
                                      "reverse_lunge", "high_knee_run", "skater_step"}),
    ("Bileğim ağrıyor.", {"floor_push_up", "forearm_plank", "side_plank", "bear_crawl",
                          "mountain_climber", "bird_dog", "pull_up", "kettlebell_swing"}),
    ("Omzumda sakatlık var.", {"floor_push_up", "forearm_plank", "side_plank", "bear_crawl",
                               "mountain_climber", "shoulder_circles", "dumbbell_overhead_press"}),
])
def test_injury_note_removes_movements_that_load_that_joint(note, banned):
    tags = set(infer_note_movement_tags(note))
    assert not banned & {item.id for item in load_catalog() if not tags & set(item.movement_tags)}


def test_ankle_is_not_read_as_wrist():
    assert "push" not in infer_note_movement_tags("Ayak bileğim burkuldu")
    assert {"push", "jump"} <= set(infer_note_movement_tags("El ve ayak bileğim ağrıyor"))
    assert has_unrecognized_restriction("Ayağımı burktum.")
