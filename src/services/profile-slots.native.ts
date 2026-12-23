import * as SecureStore from 'expo-secure-store';
import type { ProfileSlotStorage } from '@/types/profile-api';

// One key per profile, so no single value grows past SecureStore's size limit.
export const profileSlots: ProfileSlotStorage = {
  read: (key) => SecureStore.getItemAsync(key),
  write: (key, value) => SecureStore.setItemAsync(key, value, { keychainAccessible: SecureStore.WHEN_UNLOCKED }),
};
