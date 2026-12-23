import type { ProfileForm } from './profile';

// Form text stays editable; only this DTO crosses the HTTP boundary.
export type ProfileDTO = Omit<ProfileForm, 'birthDate' | 'heightCm' | 'weightKg' | 'goal' | 'level' | 'location' | 'durationMinutes'> & {
  birthDate: string;
  heightCm: number;
  weightKg: number;
  goal: NonNullable<ProfileForm['goal']>;
  level: NonNullable<ProfileForm['level']>;
  location: NonNullable<ProfileForm['location']>;
  durationMinutes: NonNullable<ProfileForm['durationMinutes']>;
};

export type SessionRecord = { baseUrl: string; accessToken: string; expiresAt: string; lastPlanId?: string };

export type ProfileSlotStorage = {
  read(key: string): Promise<string | null>;
  write(key: string, value: string): Promise<void>;
};
export type SavedProfile = { id: number; name: string; active: boolean };
export type SessionStorage = {
  read: () => Promise<string | null>;
  write: (value: string) => Promise<void>;
  remove: () => Promise<void>;
};
