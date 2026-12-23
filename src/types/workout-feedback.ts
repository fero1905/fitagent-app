import type { BodyArea, Weekday } from './profile';

export type FeedbackInput = {
  status: 'completed' | 'skipped';
  difficulty: number | null;
  pain_reported: boolean;
  note: string;
  pain_areas?: BodyArea[];
};
export type WorkoutFeedback = FeedbackInput & {
  workout_id: string;
  plan_id: string;
  day: Weekday;
  workout_date: string;
  created_at: string;
  updated_at: string;
};
export type ScheduledWorkout = {
  workout_id: string;
  plan_id: string;
  day: Weekday;
  workout_date: string;
  feedback: WorkoutFeedback | null;
};
export type WorkoutProgress = {
  plan_id: string | null;
  week_start: string;
  week_end: string;
  planned: number;
  completed: number;
  skipped: number;
  unmarked: number;
  completion_rate: number | null;
  workouts: ScheduledWorkout[];
  history: WorkoutFeedback[];
};
