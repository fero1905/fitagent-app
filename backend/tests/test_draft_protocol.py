"""Run-scoped draft references, protocol ordering and safe provider diagnostics."""
import json
import logging
from copy import deepcopy
from time import monotonic

import httpx
import pytest

from backend.app import workout_agent
from backend.app.groq_client import failed_generation_diagnosis, log_http_error
from backend.app.plans import PlanIssue, PlanValidationResult
from backend.tests.test_agent import (FakeGroq, assert_no_plans, client, headers,
                                      install, latest_result, tool)


@pytest.fixture(autouse=True)
def tool_loop(monkeypatch):
    """Draft protocol of the multi-step tool loop, which plan revision still uses."""
    monkeypatch.setattr("backend.app.plan_routes.generate_weekly_plan", workout_agent.generate_agent_plan)


def assert_tool_pairs(messages):
    pending = []
    seen = set()
    for message in messages:
        if message['role'] == 'assistant' and message.get('tool_calls'):
            assert not pending
            for call in message['tool_calls']:
                assert call['id'] not in seen
                seen.add(call['id'])
                pending.append(call['id'])
        elif message['role'] == 'tool':
            assert pending and message['tool_call_id'] == pending.pop(0)
        else:
            assert not pending
    assert not pending


def test_first_three_requests_and_compact_validation_schema(client, headers):
    class ProtocolFake(FakeGroq):
        schemas = []
        def complete(self, **kwargs):
            self.schemas.append(deepcopy(kwargs['tools']))
            return super().complete(**kwargs)
    fake = install(client, ProtocolFake())
    assert client.post('/plans/generate', headers=headers, json={'mode':'groq'}).status_code == 201
    assert [len(request) for request in fake.requests[:3]] == [2,4,6]
    for request in fake.requests:
        assert_tool_pairs(request)
    assert [[item['function']['name'] for item in schemas] for schemas in fake.schemas] == [
        ['search_exercises'], ['create_workout_schedule'], ['validate_workout_plan'], []]
    schema = next(item['function']['parameters'] for item in fake.schemas[2]
                  if item['function']['name'] == 'validate_workout_plan')
    assert schema['required'] == ['draft_id'] and set(schema['properties']) == {'draft_id'}
    assert '$defs' not in schema
    call = fake.requests[3][-2]['tool_calls'][0]
    assert set(json.loads(call['function']['arguments'])) == {'draft_id'}
    assert len(json.dumps(latest_result(fake.requests[2], 'create_workout_schedule'))) < 2000


def test_batch_result_ids_match_in_order(client, headers):
    def batch(_, number):
        return {'tool_calls':[tool('search_exercises', {'limit':5}, f'a{number}'),
                              tool('search_exercises', {'limit':10}, f'b{number}')]}
    fake = install(client, FakeGroq([batch, 'schedule', 'validate', 'final']))
    assert client.post('/plans/generate', headers=headers, json={'mode':'groq'}).status_code == 201
    for request in fake.requests:
        assert_tool_pairs(request)


def test_unknown_draft_rejected_by_tool_and_final(client, headers):
    unknown = 'draft_' + 'f'*32
    actions = [
        ['search', 'schedule', lambda *_: {'tool_calls':[tool('validate_workout_plan', {'draft_id':unknown}, 'x')]}],
        [lambda *_: {'content':json.dumps({'draft_id':unknown})}],
    ]
    for sequence in actions:
        install(client, FakeGroq(sequence))
        response = client.post('/plans/generate', headers=headers, json={'mode':'groq'})
        assert response.status_code == 422 and response.json()['error']['code'] == 'agent_invalid_draft_id'
        assert_no_plans(client)


def test_draft_cannot_cross_agent_runs_even_same_owner(client, headers):
    first = install(client, FakeGroq())
    saved = client.post('/plans/generate', headers=headers, json={'mode':'groq'})
    assert saved.status_code == 201
    foreign = latest_result(first.requests[2], 'create_workout_schedule')['draft_id']
    second = install(client, FakeGroq(['search','schedule', lambda *_: {
        'tool_calls':[tool('validate_workout_plan', {'draft_id':foreign}, 'foreign')]}]))
    failed = client.post('/plans/generate', headers=headers, json={'mode':'groq'})
    assert failed.json()['error']['code'] == 'agent_invalid_draft_id'
    assert len(second.requests) == 3
    assert client.get(f"/plans/{saved.json()['id']}", headers=headers).status_code == 200
    from sqlalchemy import select
    from backend.app.models import WorkoutPlanRecord
    with client.app.state.database.sessions() as db:
        assert len(db.scalars(select(WorkoutPlanRecord)).all()) == 1


def test_final_independent_check_can_reject_previously_validated_draft(client, headers, monkeypatch):
    original = workout_agent.validate_workout_plan
    calls = 0
    def independent(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls > 1:
            return PlanValidationResult(False, (PlanIssue('duration_exceeded','days'),))
        return original(*args, **kwargs)
    monkeypatch.setattr(workout_agent, 'validate_workout_plan', independent)
    install(client, FakeGroq())
    result = client.post('/plans/generate', headers=headers, json={'mode':'groq'})
    assert result.status_code == 422 and calls >= 2
    assert_no_plans(client)


@pytest.mark.parametrize('raw,expected', [
    ('<function=validate_workout_plan>{"plan":{"private":"secret"}}</function>', ('missing_required_argument','validate_workout_plan')),
    ('<function=validate_workout_plan>{broken private}</function>', ('invalid_json_arguments','validate_workout_plan')),
    (json.dumps({'tool_calls':[{'function':{'name':'validate_workout_plan','arguments':'[]'}}]}), ('invalid_argument_shape','validate_workout_plan')),
    (json.dumps({'name':'search_exercises','arguments':{'private':'secret'}}), ('unexpected_argument','search_exercises')),
    ('<function=private_unknown>{"secret":1}</function>', ('unknown_tool','unknown')),
    ('private reasoning <function=validate_workout_plan>{}</function>', ('unknown','unknown')),
    ('<function=validate_workout_plan>{"draft_id":"x"}</function>', ('unknown','validate_workout_plan')),
    (json.dumps({'tool_calls':[]}), ('unknown','unknown')),
    (None, ('unknown','unknown')),
])
def test_failed_generation_is_only_classified_in_memory(raw, expected, caplog):
    caplog.set_level(logging.WARNING, logger='fitagent.agent')
    body = {'error':{'code':'tool_use_failed','failed_generation':raw,'message':'private key secret profile'}}
    assert failed_generation_diagnosis(body, workout_agent.tool_schemas()) == expected
    log_http_error(httpx.Response(400, json=body), monotonic()+1, tools=workout_agent.tool_schemas())
    assert f'category={expected[0]} tool={expected[1]}' in caplog.text
    assert 'status=400' in caplog.text and 'provider_code=tool_use_failed' in caplog.text
    for private in ('private','secret','reasoning','failed_generation','draft_id'):
        assert private not in caplog.text


def test_api_pre_save_validator_still_blocks_agent_plan(client, headers, monkeypatch):
    from backend.app import plan_routes
    monkeypatch.setattr(plan_routes, 'validate_workout_plan', lambda *args, **kwargs:
                        PlanValidationResult(False, (PlanIssue('duration_exceeded','days'),)))
    install(client, FakeGroq())
    result = client.post('/plans/generate', headers=headers, json={'mode':'groq'})
    assert result.status_code == 422 and result.json()['error']['code'] == 'invalid_plan'
    assert_no_plans(client)


def test_no_new_tool_calls_after_successful_validation(client, headers):
    fake = install(client, FakeGroq(['search','schedule','validate','schedule']))
    result = client.post('/plans/generate', headers=headers, json={'mode':'groq'})
    assert result.status_code == 502 and result.json()['error']['code'] == 'agent_invalid_tool_request'
    assert len(fake.requests) == 4
    assert_no_plans(client)


def test_diverse_candidate_cap_preserves_eligibility_and_order():
    from backend.app.exercises import load_catalog, search_exercises
    eligible = search_exercises(load_catalog(), location='home', level='beginner',
                                equipment=[], avoid_movement_tags=['squat'], goal='general_fitness', limit=50)
    chosen = workout_agent.diverse_candidates(eligible, 12)
    assert len(chosen) == min(12, len(eligible))
    assert {item.id for item in chosen} <= {item.id for item in eligible}
    assert all(not item.required_equipment and 'squat' not in item.movement_tags for item in chosen)
    assert {item.muscle_groups[0] for item in chosen} == {item.muscle_groups[0] for item in eligible}
    assert chosen == workout_agent.diverse_candidates(eligible, 12)


def test_final_request_has_configured_budget_and_no_tool_fields(monkeypatch):
    from backend.app.config import Settings
    from backend.app.groq_client import GroqClient
    from backend.tests.test_agent import mock_transport
    def handler(request):
        payload = json.loads(request.content)
        assert 'tools' not in payload and 'tool_choice' not in payload
        assert payload['max_completion_tokens'] == 640
        return httpx.Response(200, json={'choices':[{'finish_reason':'stop', 'message':{'content':'{}'}}]})
    mock_transport(monkeypatch, handler)
    adapter = GroqClient(Settings(database_url='sqlite:///:memory:', groq_api_key='test-key', groq_final_tokens=640))
    assert adapter.complete(messages=[], tools=[], timeout=1)['content'] == '{}'
