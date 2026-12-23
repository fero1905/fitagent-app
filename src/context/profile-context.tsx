import { createContext, use, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';

import { ApiError } from '@/services/api-client';
import { profileService } from '@/services/profile-service';
import { emptyProfile, type ProfileForm } from '@/types/profile';
import type { SavedProfile } from '@/types/profile-api';

type ProfileContextValue = {
  profile: ProfileForm;
  setProfile: (next: ProfileForm | ((current: ProfileForm) => ProfileForm)) => void;
  status: 'loading' | 'ready' | 'error';
  loadError: unknown;
  saveError: unknown;
  saving: boolean;
  hasSavedProfile: boolean;
  sessionVersion: number;
  reloadProfile: () => Promise<void>;
  saveProfile: () => Promise<boolean>;
  startNewSession: () => Promise<void>;
  profiles: SavedProfile[];
  switching: boolean;
  switchError: unknown;
  switchProfile: (id: number) => Promise<void>;
  addProfile: () => Promise<boolean>;
};

const ProfileContext = createContext<ProfileContextValue | null>(null);

export function ProfileProvider({ children }: { children: ReactNode }) {
  const [profile, updateProfile] = useState<ProfileForm>(emptyProfile);
  const [status, setStatus] = useState<ProfileContextValue['status']>('loading');
  const [loadError, setLoadError] = useState<unknown>(null);
  const [saveError, setSaveError] = useState<unknown>(null);
  const [saving, setSaving] = useState(false);
  const [hasSavedProfile, setHasSavedProfile] = useState(false);
  const [sessionVersion, setSessionVersion] = useState(0);
  const [profiles, setProfiles] = useState<SavedProfile[]>([]);
  const [switching, setSwitching] = useState(false);
  const [switchError, setSwitchError] = useState<unknown>(null);
  const loading = useRef<Promise<void> | null>(null);
  const savingNow = useRef(false);

  const refreshProfiles = useCallback(async () => {
    try { setProfiles(await profileService.listProfiles()); } catch { /* Keep the last list. */ }
  }, []);

  const reloadProfile = useCallback(async () => {
    if (loading.current) return loading.current;
    setStatus('loading');
    setLoadError(null);
    loading.current = (async () => {
      try {
        const restored = await profileService.restore();
        updateProfile(restored ?? { ...emptyProfile });
        setHasSavedProfile(restored !== null);
        await refreshProfiles();
        setStatus('ready');
      } catch (error) {
        setLoadError(error);
        setStatus('error');
      }
    })();
    try { await loading.current; } finally { loading.current = null; }
  }, [refreshProfiles]);

  useEffect(() => { void reloadProfile(); }, [reloadProfile]);

  const setProfile = useCallback<ProfileContextValue['setProfile']>((next) => {
    if (savingNow.current) return;
    updateProfile(next);
    setSaveError(null);
  }, []);

  const saveProfile = useCallback(async () => {
    if (savingNow.current || status !== 'ready') return false;
    savingNow.current = true;
    setSaving(true);
    setSaveError(null);
    try {
      const saved = await profileService.save(profile);
      updateProfile(saved);
      setHasSavedProfile(true);
      await refreshProfiles();
      return true;
    } catch (error) {
      // Keep every form field intact on network, validation, or storage failure.
      setSaveError(error);
      return false;
    } finally {
      savingNow.current = false;
      setSaving(false);
    }
  }, [profile, status, refreshProfiles]);

  const startNewSession = useCallback(async () => {
    try {
      await profileService.forgetInvalidSession(loadError instanceof ApiError && loadError.status === 401);
      updateProfile({ ...emptyProfile });
      await refreshProfiles();
      setSessionVersion(version => version + 1);
      setHasSavedProfile(false);
      setLoadError(null);
      setSaveError(null);
      setStatus('ready');
    } catch {
      const error = new ApiError('storage');
      setLoadError(error);
      setSaveError(error);
    }
  }, [loadError, refreshProfiles]);

  const switchProfile = useCallback(async (id: number) => {
    if (savingNow.current) return;
    savingNow.current = true;
    setSwitching(true);
    setSwitchError(null);
    const previous = profiles.find(item => item.active)?.id;
    try {
      await profileService.activate(id);
      const restored = await profileService.restore();
      updateProfile(restored ?? { ...emptyProfile });
      setHasSavedProfile(restored !== null);
      setSaveError(null);
      setSessionVersion(version => version + 1);
    } catch (error) {
      // Stay on the profile that was open.
      setSwitchError(error);
      try {
        if (previous === undefined) await profileService.startNewProfile();
        else await profileService.activate(previous);
      } catch { setLoadError(error); setStatus('error'); }
    } finally {
      await refreshProfiles();
      savingNow.current = false;
      setSwitching(false);
    }
  }, [profiles, refreshProfiles]);

  const addProfile = useCallback(async () => {
    if (savingNow.current) return false;
    try {
      await profileService.startNewProfile();
    } catch (error) {
      setSwitchError(error);
      return false;
    }
    updateProfile({ ...emptyProfile });
    setHasSavedProfile(false);
    setSaveError(null);
    setSwitchError(null);
    setSessionVersion(version => version + 1);
    await refreshProfiles();
    return true;
  }, [refreshProfiles]);

  const value = useMemo(() => ({ profile, setProfile, status, loadError, saveError, saving,
    hasSavedProfile, sessionVersion, reloadProfile, saveProfile, startNewSession,
    profiles, switching, switchError, switchProfile, addProfile }),
  [profile, setProfile, status, loadError, saveError, saving, hasSavedProfile, sessionVersion, reloadProfile, saveProfile, startNewSession,
    profiles, switching, switchError, switchProfile, addProfile]);

  return <ProfileContext value={value}>{children}</ProfileContext>;
}

export function useProfile() {
  const context = use(ProfileContext);
  if (!context) throw new Error('useProfile, ProfileProvider içinde kullanılmalıdır.');
  return context;
}
