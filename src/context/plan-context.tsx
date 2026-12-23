import { createContext, use, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { apiClient } from '@/services/api-client';
import { PlanService } from '@/services/plan-service';
import { profileService } from '@/services/profile-service';
import { WorkoutService } from '@/services/workout-service';
import type { WorkoutPlan } from '@/types/workout-plan';

type PlanContextValue = {
  service: PlanService;
  workouts: WorkoutService;
  generating: boolean;
  generationError: unknown;
  persistenceWarning: string | null;
  generate: (mode: 'rule_based' | 'groq') => Promise<WorkoutPlan | null>;
};
const PlanContext = createContext<PlanContextValue | null>(null);

export function PlanProvider({ children, version = 0 }: { children: ReactNode; version?: number }) {
  // A new profile gets new services (no shared catalog or pending requests) and no old messages.
  const { service, workouts } = useMemo(() => ({ version, service: new PlanService(apiClient, profileService),
    workouts: new WorkoutService(apiClient, profileService) }), [version]);
  const [generating, setGenerating] = useState(false);
  const [failure, setFailure] = useState<{ version: number; error: unknown } | null>(null);
  const generationError = failure?.version === version ? failure.error : null;
  const [persistenceWarning, setPersistenceWarning] = useState<string | null>(null);
  const active = useRef(true);
  const busy = useRef(false);
  useEffect(() => { active.current = true; return () => { active.current = false; }; }, []);
  const generate = useCallback(async (mode: 'rule_based' | 'groq') => {
    if (busy.current) return null;
    busy.current = true;
    setGenerating(true);
    setFailure(null);
    try {
      const result = await service.generate(mode);
      if (!active.current) return null;
      setPersistenceWarning(result.referenceSaved ? null : result.plan.id);
      return result.plan;
    } catch (error) {
      if (active.current) setFailure({ version, error });
      return null;
    } finally {
      busy.current = false;
      if (active.current) setGenerating(false);
    }
  }, [service, version]);
  const value = useMemo(() => ({ service, workouts, generating, generationError, persistenceWarning, generate }),
    [service, workouts, generating, generationError, persistenceWarning, generate]);
  return <PlanContext value={value}>{children}</PlanContext>;
}

export function usePlan() {
  const value = use(PlanContext);
  if (!value) throw new Error('usePlan requires PlanProvider');
  return value;
}
