import type { ReactNode } from 'react';
import { ActivityIndicator, Text } from 'react-native';
import { useLanguage } from '@/context/language-context';
import { useProfile } from '@/context/profile-context';
import { ApiError, apiErrorText } from '@/services/api-client';
import { FitAgentColors } from '@/constants/fitagent-theme';
import { FitAgentScreen } from './screen';
import { FieldError, PrimaryButton } from './ui';

export function ProfileGate({ children }: { children: ReactNode }) {
  const { status, loadError, reloadProfile, startNewSession } = useProfile();
  const { t } = useLanguage();
  if (status === 'ready') return children;
  return <FitAgentScreen>
    {status === 'loading' ? <>
      <ActivityIndicator color={FitAgentColors.mintDark} />
      <Text style={{ color: FitAgentColors.text }} accessibilityLiveRegion="polite">{t('Profilin yükleniyor…')}</Text>
    </> : <>
      <FieldError message={apiErrorText(loadError)} />
      <PrimaryButton label={t('Tekrar dene')} onPress={() => { void reloadProfile(); }} />
      {loadError instanceof ApiError && (loadError.status === 401 || loadError.code === 'session_server_changed') ? <>
        <PrimaryButton variant="secondary" label={t('Yeni profille devam et')} onPress={() => { void startNewSession(); }} />
      </> : null}
    </>}
  </FitAgentScreen>;
}
