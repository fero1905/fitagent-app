import { useLanguage } from '@/context/language-context';
import { router } from 'expo-router';
import { useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { ProfileSteps } from '@/components/fitagent/profile-steps';
import { Card, Chip, ChoiceCard, FieldError, FieldLabel, LabeledInput, PrimaryButton } from '@/components/fitagent/ui';
import { FitAgentColors } from '@/constants/fitagent-theme';
import { useProfile } from '@/context/profile-context';
import {
  BODY_AREAS,
  HEALTH_CONDITIONS,
  DURATIONS,
  EQUIPMENT_OPTIONS,
  GOALS,
  LEVELS,
  WEEKDAYS,
  type ProfileErrors,
} from '@/types/profile';
import { ApiError, apiErrorText } from '@/services/api-client';
import { toggleDay, validateProfile, formatBirthDateInput, profileWithLocation, toggleEquipment, sanitizeName, validateName, withPrimaryGoal, toggleAdditionalGoal, toggleItem } from '@/utils/profile';


export default function ProfileScreen() {
  const { t } = useLanguage();
  const { profile, setProfile, saveProfile, saving, saveError, startNewSession } = useProfile();
  const [submitted, setSubmitted] = useState(false);
  const [nameError, setNameError] = useState<string>();
  // Derive errors from current values: corrected fields never keep stale errors.
  const errors: ProfileErrors = submitted ? validateProfile(profile) : {};
  if (nameError) errors.name = nameError;
  if (saveError instanceof ApiError && saveError.code === 'validation_error') {
    for (const field of saveError.fields) {
      if (field in profile) errors[field as keyof ProfileErrors] = 'Bu alan sunucu tarafından kabul edilmedi.';
    }
  }

  const goToSummary = async () => {
    const nextErrors = validateProfile(profile);
    setSubmitted(true);
    setNameError(undefined);
    if (Object.keys(nextErrors).length > 0) {
      return;
    }
    if (await saveProfile()) router.dismissTo('/');
  };

  return <ProfileSteps saving={saving} validate={() => validateProfile(profile)}
    remoteFields={saveError instanceof ApiError && saveError.code === 'validation_error' ? saveError.fields : []}
    onSave={() => { void goToSummary(); }}
    footer={<>{saveError ? <FieldError message={apiErrorText(saveError)} /> : null}
      {saveError instanceof ApiError && (saveError.status === 401 || saveError.code === 'session_server_changed') ? <PrimaryButton variant="secondary"
        label={t('Yeni anonim oturumla devam et')} onPress={() => { void startNewSession(); }} /> : null}
      {Object.values(errors).some(Boolean) ? <FieldError message={t("Devam etmek için işaretlenen alanları kontrol et.")} /> : null}</>}
    steps={[
      { title: "Ana hedefin ne?",
        fields: ["goal", "additionalGoals"], content: <Card>
<View style={styles.field}>
          <View style={styles.chips}>
            {GOALS.map((goal) => (
              <ChoiceCard
                key={goal.id}
                label={goal.label}
                selected={profile.goal === goal.id}
                onPress={() => setProfile(current => withPrimaryGoal(current, goal.id))}
              />
            ))}
          </View>
          <FieldError message={errors.goal} />
        </View>
        <View style={styles.field}>
          <FieldLabel>{t("Ek hedefler")}</FieldLabel>
          <View style={styles.chips}>
            {GOALS.filter(goal => goal.id !== profile.goal).map(goal => (
              <Chip key={goal.id} label={goal.label} selected={profile.additionalGoals.includes(goal.id)}
                onPress={() => setProfile(current => toggleAdditionalGoal(current, goal.id))} />
            ))}
          </View>
          <FieldError message={errors.additionalGoals} />
        </View>
        </Card> },
      { title: "Seviyen",
        fields: ["level"], content: <Card>
<View style={styles.field}>
          <View style={styles.chips}>
            {LEVELS.map((level) => (
              <ChoiceCard
                key={level.id}
                label={level.label}
                selected={profile.level === level.id}
                onPress={() => setProfile({ ...profile, level: level.id })}
              />
            ))}
          </View>
          <FieldError message={errors.level} />
        </View>
        </Card> },
      { title: "Hangi günler?",
        fields: ["days"], content: <Card>
<View style={styles.field}>
          <View style={styles.chips}>
            {WEEKDAYS.map((day) => (
              <View key={day.id} style={styles.dayCell}><Chip
                key={day.id}
                label={day.label}
                selected={profile.days.includes(day.id)}
                onPress={() => setProfile({ ...profile, days: toggleDay(profile.days, day.id) })}
              /></View>
            ))}
          </View>
          <FieldError message={errors.days} />
        </View>
        </Card> },
      { title: "Antrenman süresi",
        fields: ["durationMinutes"], content: <Card>
<View style={styles.field}>
          <View style={styles.chips}>
            {DURATIONS.map((duration) => (
              <View key={duration} style={styles.durationCell}><Chip
                key={duration}
                label={t("{duration} dk", { duration })}
                selected={profile.durationMinutes === duration}
                onPress={() => setProfile({ ...profile, durationMinutes: duration })}
              /></View>
            ))}
          </View>
          <FieldError message={errors.durationMinutes} />
        </View>
        </Card> },
      { title: "Nerede antrenman yapacaksın?",
        fields: ["location", "equipment"], content: <Card>
<View style={styles.chips}>
          <Chip label={t("Ev")} selected={profile.location === 'home'} onPress={() => {
            setProfile(current => profileWithLocation(current, 'home'));
          }} />
          <Chip label={t("Spor salonu")} selected={profile.location === 'gym'} onPress={() => {
            setProfile(current => profileWithLocation(current, 'gym'));
          }} />
        </View>
        <FieldError message={errors.location} />
        {profile.location === 'home' ? <>
          <View style={styles.homeEquipment}>
            <FieldLabel>{t("Ekipman")}</FieldLabel>
            <View style={styles.chips}>
              {EQUIPMENT_OPTIONS.map(option => (
                <Chip key={option.id} label={option.label}
                  selected={profile.equipment.includes(option.id)}
                  onPress={() => {
                    setProfile(current => ({ ...current, equipment: toggleEquipment(current.equipment, option.id) }));
                  }} />
              ))}
            </View>
          </View>
          <FieldError message={errors.equipment} />
        </> : profile.location === 'gym' ? <Text style={styles.hint}>{t("Salon planı ekipmansız hareketlerden oluşur.")}</Text> : null}
        </Card> },
      { title: "Sağlık durumun",
        fields: ["injuryAreas", "healthConditions"], content: <Card>
        <View style={styles.field}>
          <FieldLabel>{t("Sakat veya ağrıyan bölge")}</FieldLabel>
          <View style={styles.chips}>
            {BODY_AREAS.map(area => <Chip key={area.id} label={area.label} selected={profile.injuryAreas.includes(area.id)}
              onPress={() => setProfile(current => ({ ...current, injuryAreas: toggleItem(current.injuryAreas, area.id) }))} />)}
          </View>
          <FieldError message={errors.injuryAreas} />
        </View>
        <View style={styles.field}>
          <FieldLabel>{t("Rahatsızlık")}</FieldLabel>
          <View style={styles.chips}>
            {HEALTH_CONDITIONS.map(item => <Chip key={item.id} label={item.label} selected={profile.healthConditions.includes(item.id)}
              onPress={() => setProfile(current => ({ ...current, healthConditions: toggleItem(current.healthConditions, item.id) }))} />)}
          </View>
          {profile.healthConditions.length ? <FieldError message={t("Bu durumda uygulama plan oluşturmaz. Egzersize başlamadan önce doktoruna danış.")} /> : null}
          <FieldError message={errors.healthConditions} />
        </View>
        </Card> },
      { title: "Bilgilerin",
        fields: ["name", "birthDate", "heightCm", "weightKg", "notes"], content: <Card>
<LabeledInput
          label={t("İsim Soyisim")}
          placeholder={t("İsmini ve soyismini yaz")}
          value={profile.name}
          onChangeText={(value) => {
            const name = sanitizeName(value);
            setProfile(current => ({ ...current, name }));
            setNameError(name !== value.normalize('NFC')
              ? 'Sayı ve özel karakterler isim alanına eklenemez.' : validateName(name));
          }}
          autoCapitalize="words"
          maxLength={100}
          editable={!saving}
          error={errors.name}
        />
        <LabeledInput
          label={t("Doğum tarihi")}
          placeholder={t("GG.AA.YYYY (ör. 15.04.2002)")}
          value={profile.birthDate}
          onChangeText={(value) => setProfile({ ...profile, birthDate: formatBirthDateInput(value) })}
          maxLength={10}
          editable={!saving}
          keyboardType="number-pad"
          error={errors.birthDate}
        />
        <View style={styles.measurements}><View style={styles.measurement}>
        <LabeledInput
          label={t("Boy (cm)")}
          placeholder={t("Örn. 175")}
          value={profile.heightCm}
          editable={!saving}
          onChangeText={(heightCm) => setProfile({ ...profile, heightCm })}
          keyboardType="decimal-pad"
          error={errors.heightCm}
        />
        </View><View style={styles.measurement}>
        <LabeledInput
          label={t("Kilo (kg)")}
          placeholder={t("Örn. 72,5")}
          value={profile.weightKg}
          editable={!saving}
          onChangeText={(weightKg) => setProfile({ ...profile, weightKg })}
          keyboardType="decimal-pad"
          error={errors.weightKg}
        />
        </View></View>
        <LabeledInput
          label={t("Kişisel not (isteğe bağlı)")}
          value={profile.notes}
          maxLength={1000}
          editable={!saving}
          error={errors.notes}
          onChangeText={(notes) => setProfile({ ...profile, notes })}
          multiline
          textAlignVertical="top"
          style={styles.notes}
        />



        </Card> },
    ]} />;
}

const styles = StyleSheet.create({
  measurements: { flexDirection: 'row', flexWrap: 'wrap', gap: 12 }, measurement: { flexGrow: 1, flexBasis: '46%', minWidth: 120 },
  dayCell: { flexGrow: 1, flexBasis: '28%', minWidth: 82 }, durationCell: { flexGrow: 1, flexBasis: '22%', minWidth: 110 },
  field: { gap: 8 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  hint: { color: FitAgentColors.textMuted, fontSize: 13, lineHeight: 21 },
  homeEquipment: { gap: 8, paddingTop: 12, borderTopWidth: 1, borderTopColor: FitAgentColors.border },
  notes: { minHeight: 80 },
});
