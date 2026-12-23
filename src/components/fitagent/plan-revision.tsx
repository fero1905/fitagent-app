import { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';
import { router } from 'expo-router';
import { useLanguage } from '@/context/language-context';
import { usePlan } from '@/context/plan-context';
import { planErrorText } from '@/services/plan-service';
import { FitAgentColors as C } from '@/constants/fitagent-theme';
import { WEEKDAYS } from '@/types/profile';
import type { PlanChange, PlanRevision as Result, PlanVersion } from '@/types/plan-revision';
import { Card, FieldError, PrimaryButton } from './ui';

const reasons: Record<string, string> = {
  pain_reported: 'Ağrı veya rahatsızlık kaydı bulundu. Otomatik revizyon durduruldu; mevcut plan korundu.',
  insufficient_history: 'Değerlendirme için yeterli kayıt yok. Puanlı bir tamamlanmış antrenman veya iki sonuç kaydı gerekiyor.',
  agent_keep: 'Değerlendirme tamamlandı. Mevcut planın korunması uygun bulundu.',
  no_revision_signal: 'Geri bildirimde değişiklik gerektiren bir işaret bulunmadı.',
  unchanged: 'Önerilen plan mevcut planla aynı. Yeni sürüm oluşturulmadı.',
};
const fields: Record<string, string> = { sets: 'Set', repetitions: 'Tekrar', duration_seconds: 'Süre (sn)', rest_seconds: 'Dinlenme (sn)',
  order: 'Sıra', warmup_seconds: 'Isınma (sn)', cooldown_seconds: 'Soğuma (sn)', estimated_total_seconds: 'Toplam süre (sn)',
  exercise_added: 'Egzersiz eklendi', exercise_removed: 'Egzersiz çıkarıldı' };

function ChangeList({ changes }: { changes: PlanChange[] }) {
  const { t, language } = useLanguage();
  return <View style={{ gap: 8 }}>{changes.map((change, index) => <Text key={index} style={{ color: C.textMuted, lineHeight: 21 }}>
    {t(WEEKDAYS.find(day => day.id === change.day)?.label ?? change.day)}
    {change.exercise_id ? ` · ${language === 'tr' ? change.name_tr : change.name_en}` : ''}
    {' · '}{t(fields[change.field] ?? change.field)}: {change.before ?? '—'} → {change.after ?? '—'}
  </Text>)}</View>;
}

export function PlanRevision({ planId }: { planId: string }) {
  const { t } = useLanguage();
  const { service } = usePlan();
  const [info, setInfo] = useState<PlanVersion | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const [referenceSaved, setReferenceSaved] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const busy = useRef(false);
  const active = useRef(true);
  useEffect(() => {
    active.current = true;
    void service.version(planId).then(info => { if (active.current) setInfo(info); })
      .catch(error => { if (active.current) setError(error); });
    return () => { active.current = false; };
  }, [service, planId, attempt]);
  const evaluate = async () => {
    if (busy.current) return;
    busy.current = true; setLoading(true); setError(null); setResult(null);
    try {
      const { result, referenceSaved } = await service.revise(planId);
      if (!active.current) return;
      setResult(result); setReferenceSaved(referenceSaved);
      if (result.decision === 'revise') setInfo(info => info ? { ...info, is_active: false, active_plan_id: result.plan.id } : info);
    } catch (error) { if (active.current) setError(error); }
    finally { busy.current = false; if (active.current) setLoading(false); }
  };
  const open = (id: string) => router.push({ pathname: '/plan', params: { id } });
  return <Card>
    <Text style={{ fontSize: 20, fontWeight: '800', color: C.text }}>{t('Plan değerlendirmesi')}</Text>
    {error ? <FieldError message={planErrorText(error)} /> : null}
    {loading ? <ActivityIndicator color={C.mintDark} /> : null}
    {info?.is_active ? <PrimaryButton label={t(loading ? 'Planın değerlendiriliyor…' : 'Planımı Değerlendir')} disabled={loading}
      onPress={() => { void evaluate(); }} /> : !info ? <PrimaryButton label={t('Sürüm bilgisini yeniden yükle')} onPress={() => { setError(null); setAttempt(n => n + 1); }} /> : null}
    {result ? <>
      <Text accessibilityLiveRegion="polite" style={{ color: C.mintDark, fontWeight: '700' }}>{t(result.decision === 'keep' ? 'Planın değişmedi.' : 'Yeni plan sürümü oluşturuldu.')}</Text>
      {result.decision === 'keep' ? <Text style={{ color: C.textMuted }}>{t(reasons[result.reason_code] ?? 'Mevcut plan korundu.')}</Text> : <>
        <ChangeList changes={result.changes} />
        <PrimaryButton label={t('Yeni planı aç')} onPress={() => open(result.plan.id)} />
        {!referenceSaved ? <FieldError message={t('Plan sunucuda kaydedildi ancak bu cihaz son plan bağlantısını saklayamadı. Bu sayfanın bağlantısını koru.')} /> : null}
      </>}
    </> : null}
    {info && !info.is_active ? <>
      <Text style={{ color: C.textMuted }}>{t('Önceki bir plan sürümünü görüntülüyorsun. Kayıtları korunur.')}</Text>
      {info.active_plan_id && !result ? <PrimaryButton label={t('Etkin planı aç')} onPress={() => open(info.active_plan_id!)} /> : null}
    </> : null}
    {info?.previous_plan_id ? <>
      <ChangeList changes={info.changes} />
      <PrimaryButton variant="secondary" label={t('Önceki planı görüntüle')} onPress={() => open(info.previous_plan_id!)} />
    </> : null}
  </Card>;
}
