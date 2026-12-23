import test from 'node:test';
import assert from 'node:assert/strict';
import { profileToDTO, profileFromDTO } from '../src/utils/profile-dto.ts';
import { validateProfile } from '../src/utils/profile.ts';
import { ApiClient, ApiError, apiErrorText } from '../src/services/api-client.ts';
import { ProfileService } from '../src/services/profile-service.ts';
import { english } from '../src/i18n/translations.ts';

const form = { name: 'Demo Kullanıcı', birthDate: '15.04.1990', heightCm: '175,5', weightKg: '72.5',
  goal: 'general_fitness', additionalGoals: ['endurance'], level: 'beginner', days: ['mon', 'wed'],
  durationMinutes: 30, location: 'home', equipment: ['none'], notes: 'Synthetic note.', injuryAreas: [], healthConditions: [] };
const token = 'a'.repeat(43);
const record = { baseUrl: 'http://localhost:8000', accessToken: token, expiresAt: '2099-01-01T00:00:00Z' };
const response = (data, status = 200) => new Response(JSON.stringify(data), { status });
function storage(initial = null) {
  let value = initial;
  return { read: async () => value, write: async next => { value = next; }, remove: async () => { value = null; } };
}
const errorCode = code => error => error instanceof ApiError && error.code === code;

test('default transport calls browser fetch with its global receiver', async () => {
  const original = globalThis.fetch;
  try {
    globalThis.fetch = function () { assert.equal(this, globalThis); return Promise.resolve(response({ status:'ok' })); };
    assert.deepEqual(await new ApiClient(record.baseUrl).request('/health'), { status:'ok' });
  } finally { globalThis.fetch = original; }
});

test('DTO converts date and decimals and restores form values without mutating input', () => {
  const before = structuredClone(form);
  const dto = profileToDTO(form);
  assert.equal(dto.birthDate, '1990-04-15');
  assert.equal(dto.heightCm, 175.5);
  assert.equal(dto.weightKg, 72.5);
  assert.deepEqual(profileFromDTO(dto), { ...form, heightCm: '175.5' });
  assert.deepEqual(form, before);
});

test('current field validation clears corrected errors', () => {
  assert.ok(validateProfile({ ...form, heightCm: '' }).heightCm);
  assert.equal(validateProfile(form).heightCm, undefined);
});

for (const [field, value] of [['level','invalid'],['days',['mon','mon']],['days',['bad']],
  ['durationMinutes',999],['location','unknown'],['additionalGoals',['general_fitness']],
  ['equipment',['none','mat']],['equipment',['mat','mat']],['notes','x'.repeat(1001)],
  ['heightCm','99'],['weightKg','301'],['birthDate','01.01.2015']]) {
  test(`invalid ${field}: rejected before DTO submission`, () => {
    assert.ok(validateProfile({ ...form, [field]: value })[field]);
    assert.throws(() => profileToDTO({ ...form, [field]: value }));
  });
}

test('untrusted malformed response is rejected', () => {
  for (const value of [null, {}, { ...profileToDTO(form), days: ['unknown'] }, { ...profileToDTO(form), birthDate: '1990-02-30' }]) {
    assert.throws(() => profileFromDTO(value));
  }
});

test('no stored session: startup does not access API or create a session', async () => {
  const service = new ProfileService(new ApiClient(undefined, 100, async () => { throw Error('unexpected request'); }), storage());
  assert.equal(await service.restore(), null);
});

test('save creates and persists session before profile; restart restores the same owner', async () => {
  const store = storage(); const calls = [];
  const transport = async (url, init) => {
    calls.push({ url, method: init.method, headers: init.headers, body: init.body });
    if (url.endsWith('/sessions')) return response({ ...record, tokenType: 'bearer' }, 201);
    return response({ profile: profileToDTO(form), updatedAt: '2026-12-06T00:00:00Z' });
  };
  const api = new ApiClient(record.baseUrl, 100, transport);
  await new ProfileService(api, store).save(form);
  assert.ok(await store.read());
  const restored = await new ProfileService(api, store).restore();
  assert.equal(restored.name, form.name);
  assert.deepEqual(calls.map(c => c.method), ['POST','PUT','GET']);
  assert.equal(calls[1].headers.Authorization, `Bearer ${token}`);
  assert.equal(calls[2].headers.Authorization, `Bearer ${token}`);
  assert.equal(JSON.parse(calls[1].body).birthDate, '1990-04-15');
});

test('concurrent saves share one session creation', async () => {
  let creations = 0;
  const api = new ApiClient(record.baseUrl, 100, async url => {
    if (url.endsWith('/sessions')) { creations++; return response({ ...record, tokenType: 'bearer' }, 201); }
    return response({ profile: profileToDTO(form) });
  });
  const service = new ProfileService(api, storage());
  await Promise.all([service.save(form), service.save(form)]);
  assert.equal(creations, 1);
});

test('failed token persistence stops profile submission', async () => {
  let puts = 0;
  const api = new ApiClient(record.baseUrl, 100, async (url, init) => {
    if (init.method === 'PUT') puts++;
    return response({ ...record, tokenType: 'bearer' }, 201);
  });
  const store = { ...storage(), write: async () => { throw Error('storage denied'); } };
  await assert.rejects(new ProfileService(api, store).save(form), errorCode('storage'));
  assert.equal(puts, 0);
});

for (const [status, code] of [[401,'invalid_session'],[500,'server_error'],[503,'storage_unavailable']]) {
  test(`restore preserves ${status} as an error instead of returning an empty profile`, async () => {
    const api = new ApiClient(record.baseUrl, 100, async () => response({ error: { code } }, status));
    await assert.rejects(new ProfileService(api, storage(JSON.stringify(record))).restore(), errorCode(code));
  });
}

test('only profile_not_found is interpreted as a missing profile', async () => {
  const api = new ApiClient(record.baseUrl, 100, async () => response({ error: { code: 'profile_not_found' } }, 404));
  assert.equal(await new ProfileService(api, storage(JSON.stringify(record))).restore(), null);
});

test('network failure does not replace session or mutate draft, retry succeeds', async () => {
  let online = false;
  const api = new ApiClient(record.baseUrl, 100, async () => {
    if (!online) throw new TypeError('offline');
    return response({ profile: profileToDTO(form) });
  });
  const store = storage(JSON.stringify(record));
  const service = new ProfileService(api, store);
  const draft = structuredClone(form);
  await assert.rejects(service.save(draft), errorCode('network'));
  assert.deepEqual(draft, form);
  assert.equal(JSON.parse(await store.read()).accessToken, token);
  online = true;
  assert.equal((await service.save(draft)).name, form.name);
});

test('timeout aborts request', async () => {
  const api = new ApiClient(record.baseUrl, 5, (_url, init) => new Promise((_resolve, reject) => {
    init.signal.addEventListener('abort', () => reject(new Error('aborted')), { once: true });
  }));
  await assert.rejects(api.request('/health'), errorCode('timeout'));
});

test('session bound to one backend is not sent to a different server', async () => {
  let requests = 0;
  const api = new ApiClient('http://localhost:9000', 100, async () => { requests++; return response({}); });
  await assert.rejects(new ProfileService(api, storage(JSON.stringify(record))).restore(), errorCode('session_server_changed'));
  assert.equal(requests, 0);
});

test('storage read failure and corrupted token are explicit errors', async () => {
  const api = new ApiClient(record.baseUrl);
  await assert.rejects(new ProfileService(api, { ...storage(), read: async () => { throw Error(); } }).restore(), errorCode('storage'));
  await assert.rejects(new ProfileService(api, storage('{bad')).restore(), errorCode('invalid_session'));
});

test('invalid response and malformed JSON fail explicitly', async () => {
  for (const transport of [async () => response({ profile: {} }), async () => new Response('bad')]) {
    const service = new ProfileService(new ApiClient(record.baseUrl, 100, transport), storage(JSON.stringify(record)));
    await assert.rejects(service.restore(), errorCode('invalid_response'));
  }
});

test('all user-facing API errors have an English translation', () => {
  for (const code of ['configuration','network','timeout','invalid_session','storage','session_server_changed',
    'invalid_response','validation_error','other']) assert.ok(english[apiErrorText(new ApiError(code))]);
});
