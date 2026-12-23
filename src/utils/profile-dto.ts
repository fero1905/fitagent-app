import type { ProfileDTO } from '@/types/profile-api';
import type { ProfileForm } from '@/types/profile';
import { parsePositiveFiniteNumber, validateProfile } from '@/utils/profile';

export function profileToDTO(form: ProfileForm): ProfileDTO {
  if (Object.keys(validateProfile(form)).length > 0) throw new Error('Invalid profile form');
  const [day, month, year] = form.birthDate.trim().split('.');
  return {
    ...form,
    name: form.name.normalize('NFC').trim().replace(/ +/g, ' '),
    birthDate: `${year}-${month}-${day}`,
    heightCm: parsePositiveFiniteNumber(form.heightCm)!,
    weightKg: parsePositiveFiniteNumber(form.weightKg)!,
    goal: form.goal!, level: form.level!, location: form.location!, durationMinutes: form.durationMinutes!,
  };
}

export function profileFromDTO(value: unknown): ProfileForm {
  if (!value || typeof value !== 'object') throw new Error('Invalid profile response');
  const dto = value as Record<string, unknown>;
  if (typeof dto.name !== 'string' || typeof dto.birthDate !== 'string' ||
      !/^\d{4}-\d{2}-\d{2}$/.test(dto.birthDate) || typeof dto.heightCm !== 'number' ||
      typeof dto.weightKg !== 'number' || typeof dto.notes !== 'string' ||
      !Array.isArray(dto.days) || !Array.isArray(dto.additionalGoals) || !Array.isArray(dto.equipment)) {
    throw new Error('Invalid profile response');
  }
  const [year, month, day] = dto.birthDate.split('-');
  const form = {
    name: dto.name, birthDate: `${day}.${month}.${year}`, heightCm: String(dto.heightCm),
    weightKg: String(dto.weightKg), notes: dto.notes, days: [...dto.days],
    additionalGoals: [...dto.additionalGoals], equipment: [...dto.equipment],
    goal: dto.goal, level: dto.level, location: dto.location, durationMinutes: dto.durationMinutes,
    // Older servers do not send these two answers.
    injuryAreas: Array.isArray(dto.injuryAreas) ? [...dto.injuryAreas] : [],
    healthConditions: Array.isArray(dto.healthConditions) ? [...dto.healthConditions] : [],
  } as ProfileForm;
  if (Object.keys(validateProfile(form)).length > 0) throw new Error('Invalid profile response');
  return form;
}
