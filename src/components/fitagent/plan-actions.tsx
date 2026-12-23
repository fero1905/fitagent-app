import { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, View } from 'react-native';
import { router } from 'expo-router';
import { usePlan } from '@/context/plan-context';
import { useProfile } from '@/context/profile-context';
import { useLanguage } from '@/context/language-context';
import { FitAgentColors as C } from '@/constants/fitagent-theme';
import { planErrorText } from '@/services/plan-service';
import { ApiError } from '@/services/api-client';
import { Chip, FieldError, PrimaryButton } from './ui';

export function PlanActions({ hasPlan }: { hasPlan: boolean }) {
  const { t } = useLanguage();
  const { hasSavedProfile, profile, switching } = useProfile();
  const blocked = profile.healthConditions.length > 0;
  const { generate, generating, generationError } = usePlan();
  const [mode, setMode] = useState<'rule_based' | 'groq'>('rule_based');
  const active = useRef(true);
  useEffect(() => { active.current = true; return () => { active.current = false; }; }, []);
  const create = async () => {
    const plan = await generate(mode);
    if (plan && active.current) router.push({ pathname: '/plan', params: { id: plan.id } });
  };
  if (blocked) return <FieldError message={t('Bu durumda uygulama plan oluşturmaz. Egzersize başlamadan önce doktoruna danış.')} />;
  return <View style={s.root}>
    <View style={s.choices}>
      <Chip label="Kural tabanlı" selected={mode === 'rule_based'} onPress={() => { if (!generating) setMode('rule_based'); }} />
      <Chip label="AI ile oluştur" selected={mode === 'groq'} onPress={() => { if (!generating) setMode('groq'); }} />
    </View>
    {generating ? <View style={s.generating} accessibilityLiveRegion="polite">
      <ActivityIndicator size="small" color={C.mintDark} />
      <Text style={s.text}>{t('Plan hazırlanıyor…')}</Text>
    </View> : null}
    {generationError ? <FieldError message={planErrorText(generationError)} /> : null}
    {generationError instanceof ApiError && generationError.retryAfterSeconds
      ? <Text style={s.text}>{t('Yaklaşık {seconds} saniye sonra tekrar dene.', { seconds: generationError.retryAfterSeconds })}</Text> : null}
    <PrimaryButton variant={hasPlan ? 'secondary' : 'primary'}
      label={t(generationError ? 'Tekrar dene' : hasPlan ? 'Yeni plan oluştur' : 'Planımı Oluştur')}
      disabled={generating || switching || !hasSavedProfile} onPress={() => { void create(); }} />
  </View>;
}

const s = StyleSheet.create({
  root: { gap: 10 },
  choices: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  generating: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  text: { color: C.textMuted, fontSize: 13, lineHeight: 20 },
});
