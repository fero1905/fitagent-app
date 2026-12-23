import { useEffect, useState, type ReactNode } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { useLanguage } from '@/context/language-context';
import type { ProfileErrors } from '@/types/profile';
import { FitAgentColors as C } from '@/constants/fitagent-theme';
import { FitAgentScreen } from './screen';
import { Enter } from './motion';
import { PageHeading } from './design';
import { FieldError, PrimaryButton } from './ui';

type Step = { title: string; fields: (keyof ProfileErrors)[]; content: ReactNode };

// Transient presentation only: answers remain in the existing profile context.
export function ProfileSteps({ steps, validate, saving, onSave, footer, remoteFields = [] }: {
  steps: Step[]; validate: () => ProfileErrors; saving: boolean; onSave: () => void;
  footer: ReactNode; remoteFields?: string[];
}) {
  const { t } = useLanguage();
  const [step, setStep] = useState(0);
  const [attempted, setAttempted] = useState(false);
  const current = steps[step];
  const errors = attempted ? validate() : {};
  const messages = current.fields.map(field => errors[field]).filter((text): text is string => Boolean(text));
  const remoteStep = remoteFields.length ? steps.findIndex(item => item.fields.some(field => remoteFields.includes(field))) : -1;
  useEffect(() => {
    let active = true;
    if (remoteStep >= 0) void Promise.resolve().then(() => {
      if (active) { setStep(remoteStep); setAttempted(true); }
    });
    return () => { active = false; };
  }, [remoteStep]);
  const next = () => {
    const all = validate(); // Existing validator, never a second set of rules.
    setAttempted(true);
    if (current.fields.some(field => all[field])) return;
    setStep(value => value + 1); setAttempted(false);
  };
  const save = () => {
    const all = validate();
    const first = steps.findIndex(item => item.fields.some(field => all[field]));
    if (first >= 0) { setStep(first); setAttempted(true); }
    onSave(); // Unchanged final handler still owns full validation and the API call.
  };
  return <FitAgentScreen contentKey={step} footer={<>
    {messages.slice(0, 1).map(message => <FieldError key={message} message={t(message)} />)}
    {footer}
    <View style={s.actions}>
      {step > 0 ? <View style={s.back}><PrimaryButton variant="secondary" label={t('Geri')} disabled={saving}
        onPress={() => { setStep(value => value - 1); setAttempted(false); }} /></View> : null}
      <View style={s.forward}><PrimaryButton disabled={saving}
        label={t(step === steps.length - 1 ? saving ? 'Profilin kaydediliyor…' : 'Kaydet' : 'Devam Et')}
        onPress={step === steps.length - 1 ? save : next} /></View>
    </View>
  </>}>
    <View style={s.progress} accessibilityLabel={t('Adım {step} / {total}', { step: step + 1, total: steps.length })}>
      <Text style={s.caption} accessibilityLiveRegion="polite">{step + 1} / {steps.length}</Text>
      <View style={s.segments}>{steps.map((item, index) => <View key={item.title}
        style={[s.segment, index <= step && s.activeSegment]} />)}</View>
    </View>
    <Enter key={step} style={{ gap: 12 }}>
      <PageHeading title={t(current.title)} />
      {current.content}
    </Enter>

  </FitAgentScreen>;
}
const s = StyleSheet.create({
  progress: { gap: 6 }, caption: { color: C.silver, fontSize: 13, fontWeight: '700' },
  segments: { flexDirection: 'row', gap: 6 }, segment: { flex: 1, height: 4, backgroundColor: C.border, borderRadius: 2 },
  activeSegment: { backgroundColor: C.mint }, actions: { flexDirection: 'row', flexWrap: 'wrap', gap: 12, paddingVertical: 8 },
  back: { flex: 1, minWidth: 90 }, forward: { flex: 2, minWidth: 160 },
});
