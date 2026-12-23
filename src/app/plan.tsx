import { useEffect, useState } from 'react';
import { router, useLocalSearchParams } from 'expo-router';
import { ActivityIndicator, StyleSheet, Text, View } from 'react-native';
import { BODY_AREAS, WEEKDAYS } from '@/types/profile';
import { Disclosure } from '@/components/fitagent/compact-panels';
import { FitAgentScreen } from '@/components/fitagent/screen';
import { Card, FieldError, PrimaryButton } from '@/components/fitagent/ui';
import { FitAgentColors as C } from '@/constants/fitagent-theme';
import { usePlan } from '@/context/plan-context';
import { labelForGoal } from '@/utils/profile';
import { useLanguage } from '@/context/language-context';
import { ApiError } from '@/services/api-client';
import { planErrorText } from '@/services/plan-service';
import type { PlanView } from '@/types/workout-plan';
import { PlanWorkspace } from '@/components/fitagent/plan-workspace';

type LoadState = { status: 'loading' | 'empty' | 'not_found' | 'error'; error?: unknown } |
  { status: 'ready'; value: PlanView };

export default function PlanScreen() {
  const { id } = useLocalSearchParams<{ id?: string | string[] }>();
  const planId = Array.isArray(id) ? id[0] : id;
  return <PlanContent key={planId ?? 'latest'} planId={planId} />;
}

function PlanContent({ planId }: { planId?: string }) {
  const { t, language } = useLanguage();
  const { service, persistenceWarning } = usePlan();
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<LoadState>({ status: 'loading' });
  useEffect(() => {
    let active = true;
    void service.load(planId).then(value => {
      if (active) setState(value ? { status: 'ready', value } : { status: 'empty' });
    }).catch(error => {
      if (active) setState(error instanceof ApiError && error.code === 'plan_not_found' && error.status === 404
        ? { status: 'not_found' } : { status: 'error', error });
    });
    return () => { active = false; };
  }, [service, planId, attempt]);
  const retry = () => { setState({ status: 'loading' }); setAttempt(value => value + 1); };
  const seconds = (value: number) => t('{seconds} sn', { seconds: value });
  const time = (value: number) => value % 60
    ? t('{minutes} dk {seconds} sn', { minutes: Math.floor(value / 60), seconds: value % 60 })
    : t('{minutes} dk', { minutes: value / 60 });
  const plan = state.status === 'ready' ? state.value.plan : null;
  const home = () => router.dismissTo('/');
  return <FitAgentScreen>
    {state.status === 'loading' ? <View style={s.block}>
      <ActivityIndicator color={C.mintDark} /><Text style={s.body} accessibilityLiveRegion="polite">{t('Planın yükleniyor…')}</Text>
    </View> : null}
    {state.status === 'empty' ? <><Text style={s.heading}>{t('Henüz kayıtlı planın yok.')}</Text><PrimaryButton label={t('Plan oluştur')} onPress={home} /></> : null}
    {state.status === 'not_found' ? <Card><Text style={s.heading}>{t('Plan bulunamadı.')}</Text><PrimaryButton label={t('Tekrar dene')} onPress={retry} /><PrimaryButton variant="secondary" label={t('Ana sayfa')} onPress={home} /></Card> : null}
    {state.status === 'error' ? <Card><FieldError message={planErrorText(state.error)} /><PrimaryButton label={t('Tekrar dene')} onPress={retry} /></Card> : null}
    {state.status === 'ready' && plan ? <>
      <View style={s.summaryTop}>
        <Text style={s.heading}>{labelForGoal(plan.goal, language)}</Text>
        <Text style={s.meta}>{plan.generated_by === 'llm_agent' ? '✦ FitAgent AI' : t('Kural tabanlı')} · {new Date(plan.created_at).toLocaleDateString(language === 'tr' ? 'tr-TR' : 'en-GB')}</Text>
      </View>
      {plan.protected_areas?.length ? <View>
        <Text style={s.protected}>{t('Korunan: {areas}', { areas: BODY_AREAS.filter(item => plan.protected_areas?.includes(item.id)).map(item => t(item.label)).join(', ') })}</Text>
        <Text style={s.meta}>{t('Tıbbi değerlendirme değildir.')}</Text>
      </View> : null}
      {persistenceWarning === plan.id ? <FieldError message={t('Plan sunucuda kaydedildi ancak bu cihaz son plan bağlantısını saklayamadı. Bu sayfanın bağlantısını koru.')} /> : null}
      <PlanWorkspace key={plan.id} view={state.value} time={time} seconds={seconds} />
      {plan.ai_summary ? <Disclosure title={t('Plan özeti')}>
        <Text style={s.body}>{plan.ai_summary}</Text>
        {plan.personalization_reasons?.map(reason => <Text key={reason} style={s.body}>• {reason}</Text>)}
        {plan.days.filter(day => day.reason).map(day => <Text key={day.day} style={s.body}>{t(WEEKDAYS.find(item => item.id === day.day)!.label)}: {day.reason}</Text>)}
      </Disclosure> : null}
    </> : null}
  </FitAgentScreen>;
}

const s = StyleSheet.create({
  summaryTop: { gap: 2 }, block: { gap: 10, alignItems: 'center', padding: 20 },
  heading: { color: C.text, fontSize: 20, fontWeight: '800', lineHeight: 27 },
  body: { color: C.textMuted, fontSize: 13, lineHeight: 21 },
  meta: { color: C.textMuted, fontSize: 12, lineHeight: 18 },
  protected: { color: C.mintDark, fontSize: 14, fontWeight: '700', lineHeight: 21 },
});
