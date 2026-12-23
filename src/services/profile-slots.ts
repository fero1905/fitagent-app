import type { ProfileSlotStorage } from '@/types/profile-api';

// Web demo only; Metro uses profile-slots.native.ts on iOS and Android.
export const profileSlots: ProfileSlotStorage = {
  async read(key) { return globalThis.localStorage.getItem(key); },
  async write(key, value) { globalThis.localStorage.setItem(key, value); },
};
