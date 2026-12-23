import logging

import httpx
import pytest

from backend.app.config import Settings
from backend.app.errors import APIError
from backend.app.groq_client import GroqClient


@pytest.mark.parametrize('body,expected', [
    ({'error': {'message': 'Rate limit on tokens per minute (TPM): Limit 8000, Used 4000.'}}, 'tpm'),
    ({'error': {'limit_type': 'requests_per_minute', 'message': 'limited'}}, 'rpm'),
    ({'error': {'message': 'Requests per day (RPD) exceeded'}}, 'rpd'),
    ({'error': {'message': 'Tokens per day (TPD) exceeded'}}, 'tpd'),
    ({'error': {'message': 'TPM or RPM exceeded'}}, 'multiple'),
    ({'error': {'type': 'tokens', 'message': 'Rate limit reached'}}, 'unknown'),
    ({'error': {'message': 'Rate limit reached'}}, 'unknown'),
])
def test_rate_limit_diagnostics_are_allowlisted(monkeypatch, caplog, body, expected):
    caplog.set_level(logging.INFO, logger='fitagent.agent')
    key = 'secret-api-key'
    body['private_profile'] = 'private-personal-data'
    body['error']['message'] = body['error'].get('message', '') + ' private-provider-detail'
    count = 0
    def handler(request):
        nonlocal count
        count += 1
        return httpx.Response(429, json=body, headers={
            'retry-after': '8.5', 'x-ratelimit-limit-tokens': '8000',
            'x-ratelimit-remaining-tokens': '0', 'x-ratelimit-limit-requests': '1000'})
    original = httpx.Client
    monkeypatch.setattr('backend.app.groq_client.httpx.Client', lambda **kwargs:
                        original(**kwargs, transport=httpx.MockTransport(handler)))
    client = GroqClient(Settings(database_url='sqlite:///:memory:', groq_api_key=key, groq_max_retries=0))
    with pytest.raises(APIError) as exc:
        client.complete(messages=[{'role': 'user', 'content': 'private-input'}], tools=[], timeout=1)
    assert exc.value.code == ('groq_daily_limit' if expected in ('rpd', 'tpd') else 'groq_rate_limited') and exc.value.status == 429
    assert count == 1, 'retries are disabled here; see test_generation.py'
    assert f'status=429 limit_type={expected} ' in caplog.text
    assert 'retry_after_seconds=8.5' in caplog.text
    assert 'token_limit=8000' in caplog.text
    for secret in (key, 'private-provider-detail', 'private-personal-data', 'private-input'):
        assert secret not in caplog.text


@pytest.mark.parametrize('retry', ['untrusted-header-secret', 'NaN', '-1', '99999999999999999999'])
def test_untrusted_headers_and_broken_error_body_are_not_logged(monkeypatch, caplog, retry):
    caplog.set_level(logging.INFO, logger='fitagent.agent')
    original = httpx.Client
    monkeypatch.setattr('backend.app.groq_client.httpx.Client', lambda **kwargs:
                        original(**kwargs, transport=httpx.MockTransport(lambda _: httpx.Response(
                            429, text='private broken error body', headers={'retry-after': retry,
                            'x-ratelimit-limit-tokens': 'private-header-value'}))))
    with pytest.raises(APIError) as exc:
        GroqClient(Settings(database_url='sqlite:///:memory:', groq_api_key='test-key')).complete(messages=[], tools=[], timeout=1)
    assert exc.value.code == 'groq_rate_limited'
    assert 'limit_type=unknown' in caplog.text and 'retry_after_seconds=None' in caplog.text
    assert 'private' not in caplog.text and 'untrusted-header-secret' not in caplog.text


def test_retry_after_http_date_is_normalized():
    from backend.app.groq_client import _retry_after
    seconds, date = _retry_after('Wed, 09 Dec 2026 12:30:00 GMT')
    assert date == '2026-12-09T12:30:00+00:00' and seconds >= 0


def test_truncated_output_stops_without_retry_or_logging_content(monkeypatch, caplog):
    count = 0
    def handler(request):
        nonlocal count
        count += 1
        assert __import__('json').loads(request.content)['max_completion_tokens'] == 512
        return httpx.Response(200, json={'choices': [{'finish_reason': 'length',
            'message': {'content': 'private truncated plan content'}}]})
    original = httpx.Client
    monkeypatch.setattr('backend.app.groq_client.httpx.Client', lambda **kwargs:
                        original(**kwargs, transport=httpx.MockTransport(handler)))
    with pytest.raises(APIError) as exc:
        GroqClient(Settings(database_url='sqlite:///:memory:', groq_api_key='test-key')).complete(messages=[], tools=[], timeout=1)
    assert exc.value.code == 'groq_output_truncated' and count == 1
    assert 'private' not in caplog.text


def test_compact_tools_preserve_seven_day_plan_and_reduce_search_payload():
    import json
    from backend.app.exercises import load_catalog, search_exercises, candidate_summaries
    from backend.app.schemas import ProfileInput
    from backend.app.plans import validate_workout_plan
    from backend.app.workout_agent import generate_agent_plan
    from backend.tests.test_agent import FakeGroq, latest_result

    profile = ProfileInput(name='Demo User', birthDate='1990-04-15', heightCm=175.5, weightKg=72.5,
                           goal='general_fitness', additionalGoals=[], level='advanced',
                           days=['mon','tue','wed','thu','fri','sat','sun'], durationMinutes=60,
                           location='home', equipment=['dumbbell','mat','bench','resistance_band','kettlebell','pull_up_bar','jump_rope'])
    catalog = load_catalog()
    fake = FakeGroq()
    plan = generate_agent_plan(profile, catalog, avoid_movement_tags=[], client=fake, timeout_seconds=20)
    assert len(plan.days) == 7 and all(day.exercises for day in plan.days)
    assert validate_workout_plan(plan, profile, catalog).valid
    search = latest_result(fake.requests[1], 'search_exercises')['items']
    assert all(set(item) == {'id','muscle_groups','exercise_type'} for item in search)
    items = search_exercises(catalog, location=profile.location, level=profile.level,
                             equipment=profile.equipment, goal=profile.goal, limit=50)
    old = [dict(summary, exercise_type=item.exercise_type) for summary, item in zip(candidate_summaries(items),items)]
    assert len(search) <= 12 and all(item['id'] for item in search)
    result = latest_result(fake.requests[2], 'create_workout_schedule')
    assert 'plan' not in result and len(result['summary']['days']) == 7
    assert all((item.repetitions is None) != (item.duration_seconds is None)
               for day in plan.days for item in day.exercises)
