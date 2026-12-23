import { ApiClient, ApiError } from '@/services/api-client';
import type { SessionRecord } from '@/types/profile-api';
import type { CatalogExercise, PlanView, WorkoutPlan } from '@/types/workout-plan';
import { GOALS, WEEKDAYS } from '@/types/profile';
import type { PlanChange, PlanRevision, PlanVersion } from '@/types/plan-revision';

export const PLAN_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
type SessionOwner = {
  getSession(): Promise<SessionRecord | null>;
  rememberPlan(id: string, owner: SessionRecord): Promise<void>;
};
const record = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null;
const integer = (value: unknown, min = 0): value is number => Number.isSafeInteger(value) && (value as number) >= min;

const optionalText = (value: unknown) => value === undefined || value === null || typeof value === 'string';

function readChanges(value: unknown): PlanChange[] {
  if (!Array.isArray(value) || !value.every(item => record(item) && typeof item.day === 'string' &&
      typeof item.field === 'string' && ['before', 'after'].every(key => item[key] === null ||
        typeof item[key] === 'string' || typeof item[key] === 'number') &&
      ['exercise_id', 'name_tr', 'name_en'].every(key => item[key] === null || typeof item[key] === 'string'))) throw new ApiError('invalid_response');
  return value as PlanChange[];
}

export function readWorkoutPlan(value: unknown): WorkoutPlan {
  if (!record(value) || typeof value.id !== 'string' || !PLAN_ID.test(value.id) ||
      typeof value.created_at !== 'string' || !Number.isFinite(Date.parse(value.created_at)) ||
      !GOALS.some(goal => goal.id === value.goal) || !['rule_based', 'llm_agent'].includes(String(value.generated_by)) ||
      !Array.isArray(value.avoid_movement_tags) || !value.avoid_movement_tags.every(x => typeof x === 'string') ||
      !Array.isArray(value.days) || value.days.length === 0 || value.days.length > 7) throw new ApiError('invalid_response');
  if (value.protected_areas !== undefined &&
      !(Array.isArray(value.protected_areas) && value.protected_areas.every(x => typeof x === 'string'))) {
    throw new ApiError('invalid_response');
  }
  if (!optionalText(value.ai_summary) || (value.personalization_reasons !== undefined &&
      !(Array.isArray(value.personalization_reasons) && value.personalization_reasons.every(x => typeof x === 'string')))) {
    throw new ApiError('invalid_response');
  }
  const days = new Set();
  for (const day of value.days) {
    if (!record(day) || !WEEKDAYS.some(item => item.id === day.day) || days.has(day.day) ||
        !integer(day.warmup_seconds) || !integer(day.cooldown_seconds) || !integer(day.estimated_total_seconds, 1) ||
        !optionalText(day.focus) || !optionalText(day.reason) ||
        !Array.isArray(day.exercises) || day.exercises.length === 0 || day.exercises.length > 100) throw new ApiError('invalid_response');
    days.add(day.day);
    for (const [index, exercise] of day.exercises.entries()) {
      if (!record(exercise) || typeof exercise.exercise_id !== 'string' || !/^[a-z][a-z0-9_]*$/.test(exercise.exercise_id) ||
          exercise.order !== index + 1 || !integer(exercise.sets, 1) || !integer(exercise.rest_seconds) ||
          !((integer(exercise.repetitions, 1) && exercise.duration_seconds === null) ||
            (exercise.repetitions === null && integer(exercise.duration_seconds, 1)))) throw new ApiError('invalid_response');
    }
  }
  return value as unknown as WorkoutPlan;
}

export class PlanService {
  private pendingGeneration: Promise<{ plan: WorkoutPlan; referenceSaved: boolean }> | null = null;
  private catalog = new Map<string, CatalogExercise>();
  private pendingRevisions = new Map<string, Promise<{ result: PlanRevision; referenceSaved: boolean }>>();

  constructor(private api: ApiClient, private owner: SessionOwner) {}

  private async session(): Promise<SessionRecord> {
    const session = await this.owner.getSession();
    if (!session) throw new ApiError('session_required', 401);
    return session;
  }

  private async checkOwner(owner: SessionRecord): Promise<void> {
    const current = await this.owner.getSession();
    if (!current || current.accessToken !== owner.accessToken || current.baseUrl !== owner.baseUrl) {
      throw new ApiError('session_changed');
    }
  }

  generate(mode: 'rule_based' | 'groq'): Promise<{ plan: WorkoutPlan; referenceSaved: boolean }> {
    if (this.pendingGeneration) return this.pendingGeneration;
    this.pendingGeneration = this.generateOnce(mode).finally(() => { this.pendingGeneration = null; });
    return this.pendingGeneration;
  }

  private async generateOnce(mode: 'rule_based' | 'groq') {
    const owner = await this.session();
    const plan = readWorkoutPlan(await this.api.request('/plans/generate', 'POST', owner.accessToken,
      { mode }, mode === 'groq' ? 130000 : 10000));
    await this.checkOwner(owner);
    try {
      await this.owner.rememberPlan(plan.id, owner);
      return { plan, referenceSaved: true };
    } catch (error) {
      if (!(error instanceof ApiError) || error.code !== 'storage') throw error;
      // Backend success is real even if the device cannot remember this new ID.
      return { plan, referenceSaved: false };
    }
  }

  async version(id: string): Promise<PlanVersion> {
    const owner = await this.session();
    const value = await this.api.request(`/plans/${encodeURIComponent(id)}/version`, 'GET', owner.accessToken);
    if (!record(value) || value.plan_id !== id || typeof value.is_active !== 'boolean' ||
        ![value.previous_plan_id, value.active_plan_id].every(id => id === null || (typeof id === 'string' && PLAN_ID.test(id)))) throw new ApiError('invalid_response');
    readChanges(value.changes);
    await this.checkOwner(owner);
    return value as unknown as PlanVersion;
  }

  revise(id: string): Promise<{ result: PlanRevision; referenceSaved: boolean }> {
    const pending = this.pendingRevisions.get(id);
    if (pending) return pending;
    const request = this.reviseOnce(id).finally(() => { this.pendingRevisions.delete(id); });
    this.pendingRevisions.set(id, request);
    return request;
  }

  private async reviseOnce(id: string) {
    const owner = await this.session();
    const value = await this.api.request(`/plans/${encodeURIComponent(id)}/revise`, 'POST', owner.accessToken, {}, 130000);
    if (!record(value) || !['keep', 'revise'].includes(String(value.decision)) || typeof value.reason_code !== 'string' ||
        typeof value.replayed !== 'boolean') throw new ApiError('invalid_response');
    const plan = readWorkoutPlan(value.plan);
    const changes = readChanges(value.changes);
    if ((value.decision === 'keep' && plan.id !== id) || (value.decision === 'revise' &&
        (value.previous_plan_id !== id || plan.id === id || !changes.length))) throw new ApiError('invalid_response');
    const result = { ...value, plan, changes } as PlanRevision;
    await this.checkOwner(owner);
    if (result.decision === 'revise') {
      try { await this.owner.rememberPlan(plan.id, owner); }
      catch (error) {
        if (error instanceof ApiError && error.code === 'storage') return { result, referenceSaved: false };
        throw error;
      }
    }
    return { result, referenceSaved: true };
  }

  async load(id?: string): Promise<PlanView | null> {
    const owner = await this.owner.getSession();
    if (!owner) return null;
    const planId = id ?? owner.lastPlanId;
    if (!planId) return null;
    if (!PLAN_ID.test(planId)) throw new ApiError('plan_not_found', 404);
    const plan = readWorkoutPlan(await this.api.request(`/plans/${encodeURIComponent(planId)}`, 'GET', owner.accessToken));
    if (plan.id !== planId) throw new ApiError('invalid_response');
    const ids = [...new Set(plan.days.flatMap(day => day.exercises.map(exercise => exercise.exercise_id)))];
    const missing = ids.filter(id => !this.catalog.has(id));
    // Existing catalog endpoint now accepts batches of at most 50 IDs. Never one request per exercise.
    for (let offset = 0; offset < missing.length; offset += 50) {
      const batch = missing.slice(offset, offset + 50);
      const params = new URLSearchParams({ limit: '50' });
      batch.forEach(id => params.append('ids', id));
      const result = await this.api.request(`/exercises?${params}`);
      if (!record(result) || !Array.isArray(result.items)) throw new ApiError('invalid_response');
      for (const item of result.items) {
        if (!record(item) || typeof item.id !== 'string' || !batch.includes(item.id) ||
            !['name_tr', 'name_en', 'instructions_tr', 'instructions_en'].every(key => typeof item[key] === 'string' && item[key])) {
          throw new ApiError('invalid_response');
        }
        this.catalog.set(item.id, item as unknown as CatalogExercise);
      }
      if (batch.some(id => !this.catalog.has(id))) throw new ApiError('plan_catalog_missing');
    }
    await this.checkOwner(owner);
    return { plan, exercises: new Map(ids.map(id => [id, this.catalog.get(id)!])) };
  }
}

export function planErrorText(error: unknown): string {
  if (!(error instanceof ApiError)) return 'Plan yüklenemedi. Tekrar dene.';
  if (error.status === 401 || error.code === 'session_changed') return 'Oturumun değişti veya süresi doldu. Profilini yeniden yükle.';
  switch (error.code) {
    case 'network': return 'Sunucuya ulaşılamadı. Bağlantını kontrol edip tekrar dene.';
    case 'timeout': return 'İstek zaman aşımına uğradı. Sonuç sunucuda kaydedilmiş olabilir; otomatik tekrar yapılmadı.';
    case 'profile_not_found': return 'Önce profilini kaydetmelisin.';
    case 'plan_catalog_missing': return 'Plandaki bazı egzersizler katalogda bulunamadı. Demo sorumlusuna bildir.';
    case 'groq_not_configured': return 'AI bağlantısı sunucuda ayarlanmamış. Kural tabanlı planı seçebilir veya demo sorumlusuna bildirebilirsin.';
    case 'groq_auth_failed': return 'AI bağlantısı şu anda kullanılamıyor. Demo sorumlusuna bildir.';
    case 'groq_rate_limited': return 'AI kullanım sınırına ulaşıldı. Daha sonra tekrar dene.';
    case 'groq_daily_limit': return 'Günlük AI kullanım sınırı doldu. Yarın tekrar dene veya kural tabanlı planı seç.';
    case 'groq_request_too_large': return 'İstek AI modelinin sınırını aşıyor. Demo sorumlusuna bildir.';
    case 'groq_model_unavailable': return 'Ayarlanan AI modeli kullanılamıyor. Demo sorumlusuna bildir.';
    case 'groq_timeout': return 'AI yanıtı zaman aşımına uğradı. Tekrar dene.';
    case 'agent_attempt_limit': return 'AI geçerli bir plan oluşturamadı. Tekrar dene veya kural tabanlı planı seç.';
    case 'unrecognized_restriction': return 'Notundaki ağrı veya sakatlık ifadesi otomatik uygulanamadı. Profilindeki sağlık sorularından bölgeni seç ve ifadeyi nottan çıkar.';
    case 'medical_clearance_required': return 'Bu durumda uygulama plan oluşturmaz. Egzersize başlamadan önce doktoruna danış.';
    case 'configuration': return 'Sunucu bağlantısı ayarlanmamış. Demo sorumlusuna bildir.';
    case 'insufficient_exercises': return 'Tercihlerinle eşleşen yeterli egzersiz yok. Profilini gözden geçir.';
    case 'profile_changed': return 'Profilin bu plandan sonra değişmiş. Kayıtlı profilinle yeni plan oluştur.';
    case 'feedback_changed': return 'Değerlendirme sırasında plan veya geri bildirim değişti. Mevcut plan korundu; tekrar değerlendirebilirsin.';
    case 'plan_not_current': return 'Yalnız etkin plan değerlendirilebilir. Güncel planını aç.';
    default: return 'Plan yüklenemedi. Tekrar dene.';
  }
}
