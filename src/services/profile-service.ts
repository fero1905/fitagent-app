import { ApiClient, ApiError, apiClient } from '@/services/api-client';
import { sessionStorage } from '@/services/session-storage';
import type { ProfileForm } from '@/types/profile';
import type { ProfileSlotStorage, SavedProfile, SessionRecord, SessionStorage } from '@/types/profile-api';
import { profileSlots } from '@/services/profile-slots';
import { profileFromDTO, profileToDTO } from '@/utils/profile-dto';

// The active session stays under the original key, so data from older versions
// keeps working. Every saved profile also has its own slot holding its session.
const INDEX_KEY = 'fitagent.profiles.v1';
const slotKey = (id: number) => `fitagent.profile.v1.${id}`;
type Slot = SessionRecord & { name: string };

function memorySlots(): ProfileSlotStorage {
  const values = new Map<string, string>();
  return { read: async key => values.get(key) ?? null, write: async (key, value) => { values.set(key, value); } };
}

export class ProfileService {
  private session: SessionRecord | null = null;
  private pendingSession: Promise<SessionRecord> | null = null;
  private storageWrites: Promise<unknown> = Promise.resolve();

  private writeSerial<T>(operation: () => Promise<T>): Promise<T> {
    const next = this.storageWrites.catch(() => undefined).then(operation);
    this.storageWrites = next;
    return next;
  }

  constructor(private api: ApiClient, private storage: SessionStorage,
    private slots: ProfileSlotStorage = memorySlots()) {}

  private async index(): Promise<number[]> {
    const raw = await this.slots.read(INDEX_KEY);
    if (!raw) return [];
    const ids: unknown = JSON.parse(raw);
    return Array.isArray(ids) ? ids.filter((id): id is number => Number.isSafeInteger(id)) : [];
  }

  private async slot(id: number): Promise<Slot | null> {
    const raw = await this.slots.read(slotKey(id));
    return raw ? JSON.parse(raw) as Slot : null;
  }

  private async findSlot(token: string): Promise<{ id: number; slot: Slot } | null> {
    for (const id of await this.index()) {
      const slot = await this.slot(id);
      if (slot?.accessToken === token) return { id, slot };
    }
    return null;
  }

  // Copies the active session into its slot. A slot is only created once the
  // profile has a name, i.e. after it was saved on the server.
  private async keepActive(name?: string): Promise<void> {
    const active = await this.storedSession();
    if (!active) return;
    await this.writeSerial(async () => {
      try {
        const found = await this.findSlot(active.accessToken);
        if (!found && name === undefined) return;
        const ids = await this.index();
        const id = found?.id ?? Math.max(0, ...ids) + 1;
        await this.slots.write(slotKey(id), JSON.stringify({ ...active, name: name ?? found!.slot.name }));
        if (!found) await this.slots.write(INDEX_KEY, JSON.stringify([...ids, id]));
      } catch { throw new ApiError('storage'); }
    });
  }

  async listProfiles(): Promise<SavedProfile[]> {
    const active = await this.storedSession().catch(() => null);
    try {
      const result: SavedProfile[] = [];
      for (const id of await this.index()) {
        const slot = await this.slot(id);
        if (slot) result.push({ id, name: slot.name, active: slot.accessToken === active?.accessToken });
      }
      return result;
    } catch { throw new ApiError('storage'); }
  }

  async activate(id: number): Promise<void> {
    await this.keepActive().catch(error => { if (error.code !== 'invalid_session' && error.code !== 'session_server_changed') throw error; });
    await this.writeSerial(async () => {
      try {
        const slot = await this.slot(id);
        if (!slot) throw new Error();
        const { name: _name, ...record } = slot;
        await this.storage.write(JSON.stringify(record));
      } catch { throw new ApiError('storage'); }
      this.session = null;
    });
  }

  // The next save creates a new anonymous session; the current one stays listed.
  async startNewProfile(): Promise<void> {
    await this.keepActive();
    await this.writeSerial(async () => {
      try { await this.storage.remove(); } catch { throw new ApiError('storage'); }
      this.session = null;
    });
  }

  private async storedSession(): Promise<SessionRecord | null> {
    if (this.session) return this.session;
    let raw: string | null;
    try { raw = await this.storage.read(); } catch { throw new ApiError('storage'); }
    if (!raw) return null;
    let value: SessionRecord;
    try {
      value = JSON.parse(raw);
      if (!value || typeof value.baseUrl !== 'string' || typeof value.expiresAt !== 'string' ||
          !/^[A-Za-z0-9_-]{43}$/.test(value.accessToken)) throw new Error();
    } catch { throw new ApiError('invalid_session', 401); }
    if (value.baseUrl !== this.api.url) throw new ApiError('session_server_changed');
    this.session = value;
    return value;
  }

  private async ensureSession(): Promise<SessionRecord> {
    if (this.pendingSession) return this.pendingSession;
    this.pendingSession = (async () => {
      const saved = await this.storedSession();
      if (saved) return saved;
      const baseUrl = this.api.url;
      const response = await this.api.request('/sessions', 'POST') as Record<string, unknown> | null;
      if (!response || typeof response.accessToken !== 'string' || !/^[A-Za-z0-9_-]{43}$/.test(response.accessToken) ||
          typeof response.expiresAt !== 'string' || response.tokenType !== 'bearer') throw new ApiError('invalid_response');
      const record = { baseUrl, accessToken: response.accessToken, expiresAt: response.expiresAt };
      try { await this.storage.write(JSON.stringify(record)); } catch { throw new ApiError('storage'); }
      this.session = record;
      return record;
    })();
    try { return await this.pendingSession; } finally { this.pendingSession = null; }
  }

  async restore(): Promise<ProfileForm | null> {
    const saved = await this.storedSession();
    if (!saved) return null; // Do not create anonymous sessions until the first save.
    try {
      const profile = this.readProfile(await this.api.request('/profile', 'GET', saved.accessToken));
      await this.keepActive(profile.name);
      return profile;
    } catch (error) {
      if (error instanceof ApiError && error.status === 404 && error.code === 'profile_not_found') return null;
      throw error; // Network/auth/server errors are never an empty profile.
    }
  }

  private readProfile(value: unknown): ProfileForm {
    try { return profileFromDTO((value as { profile?: unknown })?.profile); }
    catch { throw new ApiError('invalid_response'); }
  }

  async save(form: ProfileForm): Promise<ProfileForm> {
    const payload = profileToDTO(form);
    const saved = await this.ensureSession();
    const profile = this.readProfile(await this.api.request('/profile', 'PUT', saved.accessToken, payload));
    // The profile is saved on the server even if this device cannot list it.
    await this.keepActive(profile.name).catch(() => undefined);
    return profile;
  }

  async deleteProfile(): Promise<void> {
    const saved = await this.storedSession();
    if (!saved) return;
    await this.api.request('/profile', 'DELETE', saved.accessToken);
  }

  async forgetInvalidSession(dropFromList = false): Promise<void> {
    // Explicit recovery only; never silently replace an invalid session and lose its owner.
    await this.writeSerial(async () => {
      if (dropFromList) {
        // The server rejected this session, so its list entry can never open again.
        try {
          const raw = await this.storage.read();
          const found = raw ? await this.findSlot(JSON.parse(raw).accessToken) : null;
          if (found) await this.slots.write(INDEX_KEY, JSON.stringify((await this.index()).filter(id => id !== found.id)));
        } catch { /* A broken entry must not block recovery. */ }
      }
      try { await this.storage.remove(); } catch { throw new ApiError('storage'); }
      this.session = null;
    });
  }

  async getSession(): Promise<SessionRecord | null> {
    const session = await this.storedSession();
    return session ? { ...session } : null;
  }

  async rememberPlan(id: string, owner: SessionRecord): Promise<void> {
    await this.writeSerial(async () => {
      const current = await this.storedSession();
      if (!current || current.accessToken !== owner.accessToken || current.baseUrl !== owner.baseUrl) {
        throw new ApiError('session_changed');
      }
      const next = { ...current, lastPlanId: id };
      try { await this.storage.write(JSON.stringify(next)); } catch { throw new ApiError('storage'); }
      this.session = next;
      try {
        const found = await this.findSlot(next.accessToken);
        if (found) await this.slots.write(slotKey(found.id), JSON.stringify({ ...next, name: found.slot.name }));
      } catch { /* The active record is already saved; the slot syncs on the next switch. */ }
    });
  }
}

export const profileService = new ProfileService(
  apiClient, sessionStorage, profileSlots,
);
