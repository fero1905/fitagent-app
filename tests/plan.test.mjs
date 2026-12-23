import test from 'node:test';
import assert from 'node:assert/strict';
import { ApiClient, ApiError } from '../src/services/api-client.ts';
import { ProfileService } from '../src/services/profile-service.ts';
import { PlanService, readWorkoutPlan, planErrorText } from '../src/services/plan-service.ts';
import { translate } from '../src/i18n/translations.ts';

const id = '11111111-1111-4111-8111-111111111111';
const oldId = '22222222-2222-4222-8222-222222222222';
const saved = { baseUrl: 'http://localhost:8000', accessToken: 'a'.repeat(43), expiresAt: '2099-01-01T00:00:00Z' };
const plan = { id, created_at: '2026-12-06T10:00:00Z', goal: 'general_fitness', generated_by: 'rule_based',
  avoid_movement_tags: [], days: [{ day: 'mon', warmup_seconds: 180, cooldown_seconds: 120,
    estimated_total_seconds: 450, exercises: [{ exercise_id: 'bodyweight_squat', order: 1, sets: 2,
      repetitions: 10, duration_seconds: null, rest_seconds: 30 }] }] };
const catalog = { id: 'bodyweight_squat', name_tr: 'Vücut ağırlığıyla çömelme', name_en: 'Bodyweight squat',
  instructions_tr: 'Kontrollü alçal ve doğrul.', instructions_en: 'Lower with control and stand up.' };
const response = (body, status = 200) => new Response(JSON.stringify(body), { status });
const code = expected => error => error instanceof ApiError && error.code === expected;
function storage(initial = saved) {
  let value = initial === null ? null : JSON.stringify(initial);
  return { read: async () => value, write: async next => { value = next; }, remove: async () => { value = null; } };
}
function setup(transport, initial = saved, store = storage(initial)) {
  const api = new ApiClient(saved.baseUrl, 1000, transport);
  const owner = new ProfileService(api, store);
  return { service: new PlanService(api, owner), owner, store };
}

test('generation sends only mode, reuses session, deduplicates concurrent calls and remembers ID', async () => {
  let requests = 0;
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const { service, store } = setup(async (url, init) => {
    requests++;
    assert.equal(url, `${saved.baseUrl}/plans/generate`);
    assert.deepEqual(JSON.parse(init.body), { mode: 'rule_based' });
    assert.equal(init.headers.Authorization, `Bearer ${saved.accessToken}`);
    await gate;
    return response(plan, 201);
  });
  const a = service.generate('rule_based');
  const b = service.generate('rule_based');
  assert.equal(a, b);
  release();
  assert.deepEqual(await a, { plan, referenceSaved: true });
  assert.equal(requests, 1);
  assert.equal(JSON.parse(await store.read()).lastPlanId, id);
});

test('fresh service reopens saved ID with GET and one batched catalog request; language needs no extra fetch', async () => {
  const calls = [];
  const store = storage({ ...saved, lastPlanId: id });
  const { service } = setup(async (url, init) => {
    calls.push({ url, method: init.method });
    return response(url.includes('/exercises?') ? { items: [catalog], count: 1 } : plan);
  }, saved, store);
  const loaded = await service.load();
  assert.deepEqual(loaded.plan, plan);
  assert.equal(loaded.exercises.get(catalog.id).name_tr, catalog.name_tr);
  assert.equal(loaded.exercises.get(catalog.id).name_en, catalog.name_en);
  assert.equal(calls.length, 2);
  assert.ok(calls.every(call => call.method === 'GET'));
  assert.deepEqual(new URL(calls[1].url).searchParams.getAll('ids'), [catalog.id]);
  await service.load();
  assert.equal(calls.length, 3, 'catalog cache avoids another request');
});

test('catalog batches cover more than 50 different exercise IDs without per-exercise fetch', async () => {
  const many = structuredClone(plan);
  many.days[0].exercises = Array.from({ length: 53 }, (_, index) => ({
    ...plan.days[0].exercises[0], exercise_id: `exercise_${index}`, order: index + 1,
  }));
  let batchCount = 0;
  const { service } = setup(async url => {
    if (!url.includes('/exercises?')) return response(many);
    batchCount++;
    const ids = new URL(url).searchParams.getAll('ids');
    assert.ok(ids.length <= 50);
    return response({ items: ids.map(id => ({ ...catalog, id })), count: ids.length });
  });
  const result = await service.load(id);
  assert.equal(result.exercises.size, 53);
  assert.equal(batchCount, 2);
});

for (const initial of [null, saved]) {
  test(`missing plan/session is empty and never creates a plan (${initial ? 'session' : 'no session'})`, async () => {
    const { service } = setup(async () => { throw new Error('must not fetch'); }, initial);
    assert.equal(await service.load(), null);
  });
}

test('404, network and catalog failures stay distinct without retry or losing old ID', async () => {
  for (const failure of ['plan_not_found', 'network', 'plan_catalog_missing']) {
    let count = 0;
    const { service, store } = setup(async () => {
      count++;
      if (failure === 'network') throw new TypeError('offline');
      if (failure === 'plan_not_found') return response({ error: { code: failure } }, 404);
      return count === 1 ? response(plan) : response({ items: [], count: 0 });
    }, { ...saved, lastPlanId: id });
    await assert.rejects(service.load(), code(failure));
    assert.equal(count, failure === 'plan_catalog_missing' ? 2 : 1);
    assert.equal(JSON.parse(await store.read()).lastPlanId, id);
  }
});

test('failed generation preserves old plan and never falls back to a different mode', async () => {
  const calls = [];
  const { service, store } = setup(async (url, init) => {
    calls.push(JSON.parse(init.body));
    return response({ error: { code: 'groq_not_configured' } }, 503);
  }, { ...saved, lastPlanId: oldId });
  await assert.rejects(service.generate('groq'), code('groq_not_configured'));
  assert.deepEqual(calls, [{ mode: 'groq' }]);
  assert.equal(JSON.parse(await store.read()).lastPlanId, oldId);
});

test('device reference storage failure reports real backend success with warning and preserves old reference', async () => {
  const store = storage({ ...saved, lastPlanId: oldId });
  store.write = async () => { throw Error('storage unavailable'); };
  const { service } = setup(async () => response(plan, 201), saved, store);
  const result = await service.generate('rule_based');
  assert.equal(result.plan.id, id);
  assert.equal(result.referenceSaved, false);
  assert.equal(JSON.parse(await store.read()).lastPlanId, oldId);
});

test('response from previous session cannot be remembered or shown after session reset', async () => {
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  let started;
  const called = new Promise(resolve => { started = resolve; });
  const { service, owner, store } = setup(async () => { started(); await gate; return response(plan, 201); });
  const pending = service.generate('rule_based');
  await called;
  await owner.forgetInvalidSession();
  release();
  await assert.rejects(pending, code('session_changed'));
  assert.equal(await store.read(), null);
  assert.equal(await service.load(), null);
});

test('reference writes and session deletion are serialized so an old reference cannot revive a session', async () => {
  const { owner, store } = setup(async () => { throw Error('no HTTP'); });
  const session = await owner.getSession();
  await Promise.all([owner.rememberPlan(id, session), owner.forgetInvalidSession()]);
  assert.equal(await store.read(), null);
  await assert.rejects(owner.rememberPlan(id, session), code('session_changed'));
});

for (const mutation of [
  p => { p.generated_by = 'ai'; }, p => { p.id = 'wrong'; },
  p => { p.days[0].exercises[0].repetitions = null; },
  p => { p.days[0].exercises[0].sets = '3'; }, p => { p.days = []; },
]) {
  test('malformed plan response is rejected before UI renders or reference changes', () => {
    const value = structuredClone(plan);
    mutation(value);
    assert.throws(() => readWorkoutPlan(value), code('invalid_response'));
  });
}

test('plan labels and error messages have English translations', () => {
  assert.equal(translate('en', 'Planımı Oluştur'), 'Create My Plan');
  assert.equal(translate('en', '{sets} set', { sets: 3 }), '3 sets');
  for (const key of ['network', 'timeout', 'session_changed', 'groq_not_configured', 'groq_auth_failed',
    'groq_rate_limited', 'profile_not_found', 'plan_catalog_missing', 'insufficient_exercises', 'invalid_response']) {
    const text = planErrorText(new ApiError(key));
    assert.notEqual(translate('en', text), text);
  }
});


test('rate limit keeps Retry-After, and new plan text fields are validated', async () => {
  const api = new ApiClient(saved.baseUrl, 1000, async () => new Response(
    JSON.stringify({ error: { code: 'groq_rate_limited', fields: [] } }), { status: 429, headers: { 'Retry-After': '12' } }));
  await assert.rejects(api.request('/plans/generate', 'POST'), error => error.retryAfterSeconds === 12);
  const rich = { ...plan, ai_summary: 'Özet', personalization_reasons: ['Neden'],
    days: [{ ...plan.days[0], focus: 'Üst vücut', reason: null }] };
  assert.equal(readWorkoutPlan(rich).ai_summary, 'Özet');
  assert.throws(() => readWorkoutPlan({ ...rich, personalization_reasons: [1] }), code('invalid_response'));
  for (const name of ['groq_daily_limit', 'unrecognized_restriction', 'agent_attempt_limit']) {
    const text = planErrorText(new ApiError(name, 422));
    assert.notEqual(translate('en', text), text);
  }
});
