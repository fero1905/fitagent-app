// Several profiles on one device: each keeps its own session, so its own plans.
import test from 'node:test';
import assert from 'node:assert/strict';
import { ApiClient } from '../src/services/api-client.ts';
import { ProfileService } from '../src/services/profile-service.ts';
import { profileToDTO } from '../src/utils/profile-dto.ts';

const baseUrl = 'http://localhost:8000';
const form = { name: 'Ayşe', birthDate: '15.04.1990', heightCm: '170', weightKg: '60', goal: 'general_fitness',
  additionalGoals: [], level: 'beginner', days: ['mon'], durationMinutes: 30, location: 'home',
  equipment: ['none'], notes: '', injuryAreas: [], healthConditions: [] };

function backend() {
  const profiles = new Map(); let sessions = 0;
  return new ApiClient(baseUrl, 100, async (url, init) => {
    const reply = (data, status = 200) => new Response(JSON.stringify(data), { status });
    if (url.endsWith('/sessions')) {
      const accessToken = String(++sessions).padStart(43, 'a');
      return reply({ accessToken, expiresAt: '2099-01-01T00:00:00Z', tokenType: 'bearer' }, 201);
    }
    const token = init.headers.Authorization.slice(7);
    if (init.method === 'PUT') profiles.set(token, JSON.parse(init.body));
    return profiles.has(token) ? reply({ profile: profiles.get(token) })
      : reply({ error: { code: 'profile_not_found' } }, 404);
  });
}
function memory() {
  const values = new Map();
  return { values,
    session: { read: async () => values.get('active') ?? null, write: async v => { values.set('active', v); },
      remove: async () => { values.delete('active'); } },
    slots: { read: async key => values.get(key) ?? null, write: async (key, v) => { values.set(key, v); } } };
}
const names = async service => (await service.listProfiles()).map(p => `${p.name}${p.active ? '*' : ''}`);
const planId = n => `${n}0000000-0000-4000-8000-000000000000`;

test('profiles keep their own session and last plan across switches and restarts', async () => {
  const api = backend(), store = memory();
  const service = new ProfileService(api, store.session, store.slots);
  await service.save(form);
  await service.rememberPlan(planId(1), await service.getSession());
  await service.startNewProfile();
  assert.equal(await service.restore(), null);
  assert.deepEqual(await names(service), ['Ayşe']);
  await service.save({ ...form, name: 'Mehmet' });
  await service.rememberPlan(planId(2), await service.getSession());
  assert.deepEqual(await names(service), ['Ayşe', 'Mehmet*']);

  const [first, second] = await service.listProfiles();
  await service.activate(first.id);
  assert.equal((await service.restore()).name, 'Ayşe');
  assert.equal((await service.getSession()).lastPlanId, planId(1));

  const restarted = new ProfileService(api, store.session, store.slots);
  assert.deepEqual(await names(restarted), ['Ayşe*', 'Mehmet']);
  await restarted.activate(second.id);
  assert.equal((await restarted.restore()).name, 'Mehmet');
  assert.equal((await restarted.getSession()).lastPlanId, planId(2));
});

test('a profile saved by the previous version appears in the list without being changed', async () => {
  const api = backend(), store = memory();
  const old = new ProfileService(api, store.session);
  await old.save(form);
  await old.rememberPlan(planId(3), await old.getSession());
  const before = store.values.get('active');
  const service = new ProfileService(api, store.session, store.slots);
  assert.equal((await service.restore()).name, 'Ayşe');
  assert.deepEqual(await names(service), ['Ayşe*']);
  assert.equal(store.values.get('active'), before);
});

test('abandoning a new profile adds nothing, and only a rejected session is dropped', async () => {
  const api = backend(), store = memory();
  const service = new ProfileService(api, store.session, store.slots);
  await service.save(form);
  await service.startNewProfile();
  await service.startNewProfile();
  assert.deepEqual(await names(service), ['Ayşe']);
  const [only] = await service.listProfiles();
  await service.activate(only.id);
  await service.forgetInvalidSession();          // e.g. the server address changed
  assert.deepEqual(await names(service), ['Ayşe']);
  await service.activate(only.id);
  await service.forgetInvalidSession(true);      // the server no longer accepts it
  assert.deepEqual(await names(service), []);
});

test('a deployed web app may use a relative API address; a phone app may not', () => {
  const original = globalThis.location;
  try {
    globalThis.location = { origin: 'https://fitagent.example' };
    assert.equal(new ApiClient('/api').url, 'https://fitagent.example/api');
    delete globalThis.location;
    assert.throws(() => new ApiClient('/api').url);
  } finally { globalThis.location = original; }
});
