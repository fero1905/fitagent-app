import { ApiClient, ApiError } from '@/services/api-client';
import type { SessionRecord } from '@/types/profile-api';
import type { FeedbackInput, WorkoutFeedback, WorkoutProgress } from '@/types/workout-feedback';
import { WEEKDAYS } from '@/types/profile';

// Calendar labels remain unchanged. UTC determines the initial week on every client.
export function calendarDate(value: Date): string {
  return `${value.getUTCFullYear()}-${String(value.getUTCMonth() + 1).padStart(2, '0')}-${String(value.getUTCDate()).padStart(2, '0')}`;
}
export function currentWeek(value = new Date()): string {
  const date = new Date(Date.UTC(value.getUTCFullYear(), value.getUTCMonth(), value.getUTCDate(), 12));
  date.setUTCDate(date.getUTCDate() - (date.getUTCDay() + 6) % 7);
  return calendarDate(date);
}
export function shiftWeek(week: string, offset: number): string {
  const date = new Date(`${week}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + offset * 7);
  return calendarDate(date);
}

const record = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null;
const isoDate = (value: unknown): value is string => typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value);

export function readFeedback(value: unknown): WorkoutFeedback {
  if (!record(value) || !['completed', 'skipped'].includes(String(value.status)) ||
      !(value.difficulty === null || (Number.isInteger(value.difficulty) && Number(value.difficulty) >= 1 && Number(value.difficulty) <= 5)) ||
      typeof value.pain_reported !== 'boolean' ||
      !(value.pain_areas === undefined || (Array.isArray(value.pain_areas) && value.pain_areas.every(x => typeof x === 'string'))) || typeof value.note !== 'string' || value.note.length > 500 ||
      typeof value.workout_id !== 'string' || typeof value.plan_id !== 'string' || !isoDate(value.workout_date) ||
      !WEEKDAYS.some(day => day.id === value.day) || value.workout_id !== `${value.plan_id}:${value.day}:${value.workout_date}` ||
      typeof value.created_at !== 'string' || !Number.isFinite(Date.parse(value.created_at)) ||
      typeof value.updated_at !== 'string' || !Number.isFinite(Date.parse(value.updated_at))) throw new ApiError('invalid_response');
  return value as unknown as WorkoutFeedback;
}

export function readProgress(value: unknown): WorkoutProgress {
  if (!record(value) || !(value.plan_id === null || typeof value.plan_id === 'string') ||
      !isoDate(value.week_start) || !isoDate(value.week_end) || !Array.isArray(value.workouts) || !Array.isArray(value.history) ||
      !['planned', 'completed', 'skipped', 'unmarked'].every(key => Number.isSafeInteger(value[key]) && Number(value[key]) >= 0)) {
    throw new ApiError('invalid_response');
  }
  for (const item of value.workouts) {
    if (!record(item) || item.plan_id !== value.plan_id || !isoDate(item.workout_date) ||
        !WEEKDAYS.some(day => day.id === item.day) || item.workout_id !== `${item.plan_id}:${item.day}:${item.workout_date}`) throw new ApiError('invalid_response');
    if (item.feedback !== null && readFeedback(item.feedback).workout_id !== item.workout_id) throw new ApiError('invalid_response');
  }
  value.history.forEach(readFeedback);
  const progress = value as unknown as WorkoutProgress;
  const completed = progress.workouts.filter(item => item.feedback?.status === 'completed').length;
  const skipped = progress.workouts.filter(item => item.feedback?.status === 'skipped').length;
  if (progress.planned !== progress.workouts.length || progress.completed !== completed || progress.skipped !== skipped ||
      progress.unmarked !== progress.planned - completed - skipped ||
      progress.completion_rate !== (progress.planned ? completed / progress.planned : null)) throw new ApiError('invalid_response');
  return progress;
}

export function applyFeedback(progress: WorkoutProgress, feedback: WorkoutFeedback): WorkoutProgress {
  if (!progress.workouts.some(item => item.workout_id === feedback.workout_id)) throw new ApiError('invalid_response');
  const workouts = progress.workouts.map(item => item.workout_id === feedback.workout_id ? { ...item, feedback } : item);
  const completed = workouts.filter(item => item.feedback?.status === 'completed').length;
  const skipped = workouts.filter(item => item.feedback?.status === 'skipped').length;
  return { ...progress, workouts, completed, skipped, unmarked: progress.planned - completed - skipped,
    completion_rate: progress.planned ? completed / progress.planned : null,
    history: [...progress.history.filter(item => item.workout_id !== feedback.workout_id), feedback]
      .sort((a, b) => b.workout_date.localeCompare(a.workout_date) || a.workout_id.localeCompare(b.workout_id)) };
}

export class WorkoutService {
  private pending = new Map<string, Promise<WorkoutFeedback>>();
  constructor(private api: ApiClient, private owner: { getSession(): Promise<SessionRecord | null> }) {}
  private async session(): Promise<SessionRecord> {
    const session = await this.owner.getSession();
    if (!session) throw new ApiError('session_required', 401);
    return session;
  }
  private async checkOwner(owner: SessionRecord): Promise<void> {
    const current = await this.owner.getSession();
    if (owner.accessToken !== current?.accessToken || owner.baseUrl !== current.baseUrl) throw new ApiError('session_changed');
  }
  async progress(planId: string, weekStart: string): Promise<WorkoutProgress> {
    const owner = await this.session();
    const params = new URLSearchParams({ plan_id: planId, week_start: weekStart });
    const progress = readProgress(await this.api.request(`/progress?${params}`, 'GET', owner.accessToken));
    if (progress.plan_id !== planId || progress.week_start !== weekStart) throw new ApiError('invalid_response');
    await this.checkOwner(owner);
    return progress;
  }
  save(workoutId: string, payload: FeedbackInput): Promise<WorkoutFeedback> {
    const pending = this.pending.get(workoutId);
    if (pending) return pending;
    const request = this.saveOnce(workoutId, payload).finally(() => { this.pending.delete(workoutId); });
    this.pending.set(workoutId, request);
    return request;
  }
  private async saveOnce(workoutId: string, payload: FeedbackInput): Promise<WorkoutFeedback> {
    const owner = await this.session();
    const feedback = readFeedback(await this.api.request(`/workouts/${encodeURIComponent(workoutId)}/feedback`,
      'POST', owner.accessToken, payload));
    if (feedback.workout_id !== workoutId) throw new ApiError('invalid_response');
    await this.checkOwner(owner);
    return feedback;
  }
}

export function workoutErrorText(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'network') return 'Sunucuya ulaşılamadı. Girdilerin korundu; bağlantını kontrol edip tekrar dene.';
    if (error.code === 'timeout') return 'Yanıt gecikti. Girdilerin korundu; tekrar gönderim aynı kaydı günceller.';
    if (error.status === 401 || error.code === 'session_changed') return 'Oturumun değişti veya süresi doldu. Profilini yeniden yükle.';
    if (error.code === 'invalid_workout_date') return 'Antrenman tarihi plan günüyle eşleşmiyor.';
    if (error.status === 404) return 'Plan veya antrenman bu oturumda bulunamadı.';
    if (error.code === 'validation_error') return 'Sonuç alanlarını kontrol et. Zorluk puanı 1–5 arasında olmalı.';
  }
  return 'Antrenman verileri yüklenemedi veya kaydedilemedi. Girdilerin korundu; tekrar dene.';
}
