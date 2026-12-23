import type { ProfileDTO } from './profile-api';
import type { Weekday } from './profile';

export type PlannedExercise = {
  exercise_id: string;
  order: number;
  sets: number;
  repetitions: number | null;
  duration_seconds: number | null;
  rest_seconds: number;
};
export type WorkoutDay = {
  day: Weekday;
  focus?: string | null;
  reason?: string | null;
  warmup_seconds: number;
  cooldown_seconds: number;
  estimated_total_seconds: number;
  exercises: PlannedExercise[];
};
export type WorkoutPlan = {
  id: string;
  created_at: string;
  goal: ProfileDTO['goal'];
  generated_by: 'rule_based' | 'llm_agent';
  avoid_movement_tags: string[];
  ai_summary?: string | null;
  personalization_reasons?: string[];
  protected_areas?: string[];
  days: WorkoutDay[];
};
export type CatalogExercise = {
  id: string;
  name_tr: string;
  name_en: string;
  instructions_tr: string;
  instructions_en: string;
};
export type PlanView = { plan: WorkoutPlan; exercises: Map<string, CatalogExercise> };
