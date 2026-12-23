import { useCallback, useState } from 'react';
import { router, useFocusEffect } from 'expo-router';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';
import { useLanguage } from '@/context/language-context';
import { useProfile } from '@/context/profile-context';
import { usePlan } from '@/context/plan-context';
import { profileService } from '@/services/profile-service';
import { apiErrorText } from '@/services/api-client';
import { labelForGoal, labelForLevel } from '@/utils/profile';
import { WEEKDAYS } from '@/types/profile';
import { FitAgentScreen } from '@/components/fitagent/screen';
import { Card, FieldError, PrimaryButton } from '@/components/fitagent/ui';
import { PlanActions } from '@/components/fitagent/plan-actions';
import { FitAgentColors as C } from '@/constants/fitagent-theme';

const shortDays = { mon: 'Pzt', tue: 'Sal', wed: 'Çar', thu: 'Per', fri: 'Cum', sat: 'Cmt', sun: 'Paz' } as const;
type LinkState = ({ status: 'loading' } | { status: 'ready'; hasPlan: boolean } | { status: 'error'; error: unknown }) & { key: string };

export default function HomeScreen() {
  const { t, language } = useLanguage();
  const { hasSavedProfile, profile, sessionVersion, profiles, switching, switchError, switchProfile, addProfile } = useProfile();
  const { generating } = usePlan();
  const [retry, setRetry] = useState(0);
  const referenceKey = `${sessionVersion}:${retry}`;
  const [snapshot, setLink] = useState<LinkState>({ status: 'loading', key: referenceKey });
  const link = snapshot.key === referenceKey ? snapshot : { status: 'loading' as const, key: referenceKey };
  useFocusEffect(useCallback(() => {
    let active = true;
    if (hasSavedProfile) {
      // Read only the local session reference; the plan screen loads the plan.
      void profileService.getSession().then(owner => {
        if (active) setLink({ status: 'ready', key: referenceKey, hasPlan: Boolean(owner?.lastPlanId) });
      }).catch(error => { if (active) setLink({ status: 'error', key: referenceKey, error }); });
    }
    return () => { active = false; };
  }, [hasSavedProfile, referenceKey]));
  const hasPlan = link.status === 'ready' && link.hasPlan;
  const busy = switching || generating;
  const create = async () => { if (await addProfile()) router.push('/profile'); };

  return <FitAgentScreen>
    {profiles.length ? <View style={s.profiles}>
      {profiles.map(item => <ProfileChip key={item.id} label={item.name} selected={item.active} disabled={busy}
        onPress={() => { if (!item.active) void switchProfile(item.id); }} />)}
      {hasSavedProfile ? <ProfileChip label={`+ ${t('Yeni profil')}`} disabled={busy} onPress={() => { void create(); }} /> : null}
    </View> : null}
    {switching ? <ActivityIndicator color={C.mint} /> : null}
    {switchError ? <FieldError message={apiErrorText(switchError)} /> : null}

    {!hasSavedProfile ? <PrimaryButton label={t('Profil oluştur')} onPress={() => router.push('/profile')} /> : <>
      <Card>
        <View style={s.top}>
          <Text style={s.name} accessibilityRole="header">{labelForGoal(profile.goal, language)}</Text>
          <Pressable accessibilityRole="button" accessibilityLabel={t('Düzenle')} hitSlop={10} disabled={busy}
            onPress={() => router.push('/profile')}><Text style={s.link}>{t('Düzenle')}</Text></Pressable>
        </View>
        <Text style={s.body}>{labelForLevel(profile.level, language)} · {t('{minutes} dk', { minutes: profile.durationMinutes ?? '—' })}</Text>
        <Text style={s.body}>{WEEKDAYS.filter(day => profile.days.includes(day.id)).map(day => t(shortDays[day.id])).join(' · ')}</Text>
      </Card>
      {link.status === 'error' ? <><FieldError message={apiErrorText(link.error)} /><PrimaryButton label={t('Tekrar dene')} onPress={() => setRetry(value => value + 1)} /></> : null}
      {hasPlan ? <PrimaryButton label={t('Planım')} disabled={busy} onPress={() => router.push('/plan')} /> : null}
      <PlanActions hasPlan={hasPlan} />
    </>}
  </FitAgentScreen>;
}

// Profile names are shown exactly as typed, never translated.
function ProfileChip({ label, selected = false, disabled, onPress }: {
  label: string; selected?: boolean; disabled: boolean; onPress: () => void;
}) {
  return <Pressable accessibilityRole="button" accessibilityLabel={label} accessibilityState={{ selected, disabled }}
    aria-selected={selected} disabled={disabled} onPress={onPress}
    style={({ pressed }) => [s.chip, selected && s.chipSelected, pressed && { opacity: 0.7 }]}>
    <Text numberOfLines={1} style={[s.chipText, selected && s.chipTextSelected]}>{label}</Text>
  </Pressable>;
}

const s = StyleSheet.create({
  profiles: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: { maxWidth: '100%', minHeight: 40, justifyContent: 'center', paddingHorizontal: 14, borderRadius: 999, borderWidth: 1, borderColor: C.border, backgroundColor: C.input },
  chipSelected: { borderColor: C.mint, backgroundColor: C.mintSoft },
  chipText: { color: C.textMuted, fontSize: 14, fontWeight: '600' }, chipTextSelected: { color: C.mint, fontWeight: '800' },
  top: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 12 },
  name: { flex: 1, color: C.text, fontSize: 19, fontWeight: '800', lineHeight: 26 },
  link: { color: C.mint, fontSize: 14, fontWeight: '700' },
  body: { color: C.textMuted, fontSize: 14, lineHeight: 21 },
});
