import { translate, type Language } from '@/i18n/translations';
import {
  BODY_AREAS,
  HEALTH_CONDITIONS,
  EQUIPMENT_OPTIONS,
  DURATIONS,
  GOALS,
  LEVELS,
  WEEKDAYS,
  type Equipment,
  type Goal,
  type ProfileErrors,
  type ProfileForm,
  type Weekday,
} from '@/types/profile';

export function weeklyDayCount(days: Weekday[]): number {
  return days.length;
}

export function toggleItem<T>(items: T[], item: T): T[] {
  return items.includes(item) ? items.filter(value => value !== item) : [...items, item];
}

export function toggleDay(days: Weekday[], day: Weekday): Weekday[] {
  if (days.includes(day)) {
    return days.filter((item) => item !== day);
  }
  return [...days, day];
}

export function toggleEquipment(equipment: Equipment[], item: Equipment): Equipment[] {
  if (item === 'none') {
    return equipment.includes('none') ? [] : ['none'];
  }

  const withoutNone = equipment.filter((value) => value !== 'none');
  if (withoutNone.includes(item)) {
    return withoutNone.filter((value) => value !== item);
  }
  return [...withoutNone, item];
}

export function parsePositiveInteger(value: string): number | null {
  const trimmed = value.trim();
  if (!/^\d+$/.test(trimmed)) {
    return null;
  }
  const parsed = Number(trimmed);
  if (!Number.isInteger(parsed) || parsed <= 0) {
    return null;
  }
  return parsed;
}

export function parsePositiveFiniteNumber(value: string): number | null {
  const normalized = value.trim().replace(',', '.');
  if (!/^\d+(\.\d+)?$/.test(normalized)) {
    return null;
  }
  const parsed = Number(normalized);
  if (!Number.isFinite(parsed) || parsed <= 0) {
    return null;
  }
  return parsed;
}

export function validateProfile(form: ProfileForm): ProfileErrors {
  const errors: ProfileErrors = {};

  const nameError = validateName(form.name);
  if (nameError) errors.name = nameError;

  if (!form.birthDate.trim()) {
    errors.birthDate = 'Doğum tarihi zorunludur.';
  } else if (!parseBirthDate(form.birthDate)) {
    errors.birthDate = 'Geçerli bir tarih gir: GG.AA.YYYY. Gelecek tarih seçilemez.';
  } else {
    const now = new Date();
    const utcDay = new Date(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
    const age = ageFromBirthDate(form.birthDate, utcDay);
    if (age === null || age < 18 || age > 100) errors.birthDate = 'Bu demo 18–100 yaş arası yetişkinler içindir.';
  }

  if (form.heightCm.trim().length === 0) {
    errors.heightCm = 'Boy zorunludur.';
  } else if (parsePositiveFiniteNumber(form.heightCm) === null) {
    errors.heightCm = 'Boy pozitif ve geçerli bir sayı olmalıdır.';
  } else if (Number(form.heightCm.replace(',', '.')) < 100 || Number(form.heightCm.replace(',', '.')) > 250) {
    errors.heightCm = 'Boy 100–250 cm arasında olmalıdır.';
  }

  if (form.weightKg.trim().length === 0) {
    errors.weightKg = 'Kilo zorunludur.';
  } else if (parsePositiveFiniteNumber(form.weightKg) === null) {
    errors.weightKg = 'Kilo pozitif ve geçerli bir sayı olmalıdır.';
  } else if (Number(form.weightKg.replace(',', '.')) < 30 || Number(form.weightKg.replace(',', '.')) > 300) {
    errors.weightKg = 'Kilo 30–300 kg arasında olmalıdır.';
  }

  if (!GOALS.some(item => item.id === form.goal)) {
    errors.goal = 'Bir ana hedef seçin.';
  }
  if (new Set(form.additionalGoals).size !== form.additionalGoals.length ||
      form.additionalGoals.some(goal => goal === form.goal || !GOALS.some(item => item.id === goal))) {
    errors.additionalGoals = 'Ek hedefler farklı olmalı ve ana hedefi tekrar etmemeli.';
  }

  if (!LEVELS.some(item => item.id === form.level)) {
    errors.level = 'Bir seviye seçin.';
  }

  if (form.days.length === 0 || new Set(form.days).size !== form.days.length ||
      form.days.some(day => !WEEKDAYS.some(item => item.id === day))) {
    errors.days = 'Geçerli ve farklı antrenman günleri seçin.';
  }

  if (!DURATIONS.some(item => item === form.durationMinutes)) {
    errors.durationMinutes = 'Antrenman süresini seçin.';
  }

  if (form.location !== 'home' && form.location !== 'gym') {
    errors.location = 'Ev veya spor salonunu seçin.';
  }
  if (form.location === 'home' && !isHomeEquipmentValid(form.equipment)) {
    errors.equipment = 'Ev için ekipmanlarını veya Ekipmansız seçeneğini belirle.';
  }
  if (form.location === 'gym' && (form.equipment.length !== 1 || form.equipment[0] !== 'gym')) {
    errors.equipment = 'Spor salonu tercihini yeniden seçin.';
  }
  if (form.notes.length > 1000) errors.notes = 'Not en fazla 1000 karakter olabilir.';

  if (form.injuryAreas.some(value => !BODY_AREAS.some(item => item.id === value))) errors.injuryAreas = 'Geçersiz bir seçim var.';
  if (form.healthConditions.some(value => !HEALTH_CONDITIONS.some(item => item.id === value))) errors.healthConditions = 'Geçersiz bir seçim var.';

  return errors;
}

export function isProfileValid(form: ProfileForm): boolean {
  return Object.keys(validateProfile(form)).length === 0;
}

export function labelForGoal(goal: ProfileForm['goal'], language: Language = 'tr'): string {
  return translate(language, GOALS.find((item) => item.id === goal)?.label ?? '—');
}

export function labelForLevel(level: ProfileForm['level'], language: Language = 'tr'): string {
  return translate(language, LEVELS.find((item) => item.id === level)?.label ?? '—');
}

export function labelsForDays(days: Weekday[], language: Language = 'tr'): string {
  if (days.length === 0) {
    return '—';
  }
  const order = WEEKDAYS.map((day) => day.id);
  return [...days]
    .sort((a, b) => order.indexOf(a) - order.indexOf(b))
    .map((day) => translate(language, WEEKDAYS.find((item) => item.id === day)?.label ?? '—'))
    .filter(Boolean)
    .join(', ');
}

export function labelsForEquipment(equipment: Equipment[], language: Language = 'tr'): string {
  if (equipment.includes('gym')) return translate(language, 'Spor salonu ekipmanları');
  if (equipment.length === 0) {
    return '—';
  }
  const order: Equipment[] = EQUIPMENT_OPTIONS.map((item) => item.id);
  return [...equipment]
    .sort((a, b) => order.indexOf(a) - order.indexOf(b))
    .map((item) => translate(language, EQUIPMENT_OPTIONS.find((option) => option.id === item)?.label ?? '—'))
    .filter(Boolean)
    .join(', ');
}

// The form holds DD.MM.YYYY; profile-dto.ts handles the API's ISO calendar date.
export function formatBirthDateInput(value: string): string {
  const digits = value.replace(/\D/g, '').slice(0, 8);
  return [digits.slice(0, 2), digits.slice(2, 4), digits.slice(4, 8)].filter(Boolean).join('.');
}
export function parseBirthDate(value: string, today = new Date()): Date | null {
  const match = /^(\d{2})\.(\d{2})\.(\d{4})$/.exec(value.trim());
  if (!match) return null;
  const day = Number(match[1]), month = Number(match[2]), year = Number(match[3]);
  if (year < 1900 || month < 1 || month > 12 || day < 1) return null;
  const date = new Date(year, month - 1, day);
  if (date.getFullYear() !== year || date.getMonth() !== month - 1 || date.getDate() !== day) return null;
  const currentDay = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  return date > currentDay ? null : date;
}
export function ageFromBirthDate(value: string, today = new Date()): number | null {
  const birth = parseBirthDate(value, today);
  if (!birth) return null;
  let age = today.getFullYear() - birth.getFullYear();
  if (today.getMonth() < birth.getMonth() || (today.getMonth() === birth.getMonth() && today.getDate() < birth.getDate())) age--;
  return age;
}
export function isHomeEquipmentValid(equipment: Equipment[]): boolean {
  const allowed: readonly string[] = EQUIPMENT_OPTIONS.map(item => item.id);
  return equipment.length > 0 && equipment.every(item => allowed.includes(item)) &&
    new Set(equipment).size === equipment.length &&
    !(equipment.includes('none') && equipment.length > 1);
}
export function profileWithLocation(form: ProfileForm, location: 'home' | 'gym'): ProfileForm {
  return { ...form, location, equipment: location === 'gym' ? ['gym'] : form.equipment.filter(item => item !== 'gym') };
}

export function sanitizeName(value: string): string {
  return value.normalize('NFC').replace(/[^\p{L}\p{M} '\u2019-]/gu, '');
}
export function validateName(value: string): string | undefined {
  const normalized = value.normalize('NFC').trim().replace(/ +/g, ' ');
  if (!normalized) return 'İsim Soyisim boş bırakılamaz.';
  if (normalized.length > 100) return 'İsim en fazla 100 karakter olabilir.';
  if (!/^\p{L}[\p{L}\p{M}]*(?:[ '\u2019-][\p{L}\p{M}]+)*$/u.test(normalized)) {
    return 'İsim Soyisim alanında yalnızca harf, kelimeler arasında boşluk, tire veya apostrof kullan.';
  }
  return undefined;
}
export function withPrimaryGoal(form: ProfileForm, goal: Goal): ProfileForm {
  return { ...form, goal, additionalGoals: form.additionalGoals.filter(item => item !== goal) };
}
export function toggleAdditionalGoal(form: ProfileForm, goal: Goal): ProfileForm {
  if (goal === form.goal) return form;
  return { ...form, additionalGoals: form.additionalGoals.includes(goal)
    ? form.additionalGoals.filter(item => item !== goal) : [...form.additionalGoals, goal] };
}
export function labelsForAdditionalGoals(goals: Goal[], language: Language = 'tr'): string {
  return GOALS.filter(item => goals.includes(item.id)).map(item => translate(language, item.label)).join(', ');
}
