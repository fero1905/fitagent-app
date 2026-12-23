import { useLanguage } from '@/context/language-context';
import { useState, type ReactNode } from 'react';
import {
  Animated,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
  useWindowDimensions,
  type StyleProp,
  type TextInputProps,
  type ViewStyle,
} from 'react-native';

import { Reflection, useVisualReducedMotion } from './motion';
import { FitAgentColors, FitAgentRadius, FitAgentMotion } from '@/constants/fitagent-theme';

export function Card({ children, style, featured = false }: { children: ReactNode; style?: StyleProp<ViewStyle>; featured?: boolean }) {
  return <View style={[styles.card, featured && styles.featured, style]}>{featured ? <Reflection /> : null}{children}</View>;
}

export function FieldLabel({ children }: { children: ReactNode }) {
  const { t } = useLanguage();
  return <Text style={styles.label}>{typeof children === 'string' ? t(children) : children}</Text>;
}

export function FieldError({ message }: { message?: string }) {
  const { t } = useLanguage();
  if (!message) {
    return null;
  }
  return <Text accessibilityLiveRegion="polite" style={styles.error}>{t(message)}</Text>;
}

export function LabeledInput({
  label,
  error,
  ...inputProps
}: TextInputProps & { label: string; error?: string }) {
  const { t } = useLanguage();
  const [focused, setFocused] = useState(false);
  return (
    <View style={styles.field}>
      <FieldLabel>{label}</FieldLabel>
      <TextInput
        placeholderTextColor={FitAgentColors.textMuted}
        {...inputProps}
        placeholder={inputProps.placeholder ? t(inputProps.placeholder) : undefined}
        accessibilityLabel={t(inputProps.accessibilityLabel ?? label)}
        onFocus={(event) => { setFocused(true); inputProps.onFocus?.(event); }}
        onBlur={(event) => { setFocused(false); inputProps.onBlur?.(event); }}
        style={[styles.input, inputProps.editable === false ? { opacity: 0.5 } : null, focused ? { borderColor: FitAgentColors.mintDark } : null, error ? styles.inputError : null, inputProps.style]}
      />
      <FieldError message={error} />
    </View>
  );
}

export function Chip({
  label,
  selected,
  onPress,
}: {
  label: string;
  selected: boolean;
  onPress: () => void;
}) {
  const { t } = useLanguage();
  const [focused, setFocused] = useState(false);
  return (
    <Pressable
      onFocus={() => setFocused(true)} onBlur={() => setFocused(false)}
      accessibilityRole="button"
      accessibilityLabel={t(label)}
      accessibilityState={{ selected }} aria-selected={selected}
      onPress={onPress}
      style={({ pressed }) => [
        styles.chip,
        selected ? styles.chipSelected : null,
        focused ? styles.focused : null,
        pressed ? styles.pressed : null,
      ]}>
      <Text style={[styles.chipText, selected ? styles.chipTextSelected : null]}>{selected ? '✓ ' : ''}{t(label)}</Text>
    </Pressable>
  );
}

export function ChoiceCard({ label, detail, selected, onPress }: {
  label: string; detail?: string; selected: boolean; onPress: () => void;
}) {
  const { t } = useLanguage();
  const { width, fontScale } = useWindowDimensions();
  const [focused, setFocused] = useState(false);
  return <Pressable accessibilityRole="button" accessibilityLabel={t(label)} accessibilityState={{ selected }} aria-selected={selected}
    onPress={onPress} onFocus={() => setFocused(true)} onBlur={() => setFocused(false)}
    style={({ pressed }) => [styles.choice, width >= 320 && fontScale <= 1.2 && { minWidth: 132 }, selected && styles.chipSelected, focused && styles.focused, pressed && styles.pressed]}>
    <View style={styles.choiceTop}><Text style={[styles.choiceTitle, selected && styles.chipTextSelected]}>{t(label)}</Text>
      <Text accessible={false} style={styles.choiceMark}>{selected ? '✓' : '○'}</Text></View>
    {detail ? <Text style={styles.choiceDetail}>{detail}</Text> : null}
  </Pressable>;
}

export function PrimaryButton({ label, onPress, variant = 'primary', disabled = false }: {
  label: string; onPress: () => void; variant?: 'primary' | 'secondary'; disabled?: boolean;
}) {
  const { t } = useLanguage();
  const isSecondary = variant === 'secondary';
  const reduced = useVisualReducedMotion();
  const [focused, setFocused] = useState(false);
  const [hovered, setHovered] = useState(false);
  const progress = useState(() => new Animated.Value(0))[0];
  const animate = (pressed: boolean) => {
    progress.stopAnimation();
    Animated.timing(progress, { toValue: pressed ? 1 : 0, duration: reduced ? 0 : FitAgentMotion.press,
      useNativeDriver: Platform.OS !== 'web' }).start();
  };
  return <Animated.View style={{ transform: [{ scale: reduced ? 1 : progress.interpolate({ inputRange: [0, 1], outputRange: [1, 0.98] }) }] }}>
    <Pressable accessibilityRole="button" accessibilityLabel={t(label)} accessibilityState={{ disabled }} disabled={disabled}
      onPress={onPress} onPressIn={() => animate(true)} onPressOut={() => animate(false)}
      onFocus={() => setFocused(true)} onBlur={() => setFocused(false)}
      onHoverIn={() => setHovered(true)} onHoverOut={() => setHovered(false)}
      style={({ pressed }) => [styles.button, isSecondary ? styles.buttonSecondary : styles.buttonPrimary,
        hovered && !disabled && styles.hovered, focused && styles.focused,
        pressed && styles.pressed, disabled && styles.disabled]}>
      <Text style={[styles.buttonText, isSecondary && styles.buttonTextSecondary]}>{t(label)}</Text>
    </Pressable>
  </Animated.View>;
}

const styles = StyleSheet.create({
  choice: { flexGrow: 1, flexBasis: '46%', minWidth: 220, padding: 14, gap: 6,
    borderWidth: 1, borderColor: FitAgentColors.borderStrong, borderRadius: 20, backgroundColor: FitAgentColors.input },
  choiceTop: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 10 },
  choiceTitle: { color: FitAgentColors.text, fontSize: 16, fontWeight: '700', flexShrink: 1, lineHeight: 24 },
  choiceMark: { color: FitAgentColors.mint, fontSize: 21 },
  choiceDetail: { color: FitAgentColors.textMuted, fontSize: 13, lineHeight: 21 },
  card: { backgroundColor: FitAgentColors.card, borderRadius: FitAgentRadius.card, borderWidth: 1,
    borderColor: FitAgentColors.border, padding: 16, gap: 12, position: 'relative' },
  featured: { overflow: 'hidden', borderColor: FitAgentColors.borderStrong },
  field: { gap: 9 },
  label: { color: FitAgentColors.text, fontSize: 15, fontWeight: '600', lineHeight: 22 },
  input: { backgroundColor: FitAgentColors.background, borderWidth: 1, borderColor: FitAgentColors.borderStrong,
    borderRadius: FitAgentRadius.control, color: FitAgentColors.text, fontSize: 16, minHeight: 54,
    paddingHorizontal: 16, paddingVertical: 14 },
  inputError: { borderColor: FitAgentColors.error },
  error: { color: FitAgentColors.error, fontSize: 14, fontWeight: '600', lineHeight: 22 },
  chip: { backgroundColor: FitAgentColors.input, borderWidth: 1, borderColor: FitAgentColors.border,
    borderRadius: FitAgentRadius.control, paddingHorizontal: 14, paddingVertical: 9, minHeight: 42,
    justifyContent: 'center', flexShrink: 1 },
  chipSelected: { backgroundColor: FitAgentColors.mintSoft, borderColor: FitAgentColors.mint },
  chipText: { color: FitAgentColors.textMuted, fontSize: 14, fontWeight: '600', lineHeight: 21 },
  chipTextSelected: { color: FitAgentColors.mint, fontWeight: '800' },
  button: { borderRadius: FitAgentRadius.pill, paddingVertical: 11, paddingHorizontal: 18, minHeight: 50,
    flexDirection: 'row', gap: 12, alignItems: 'center', justifyContent: 'center', borderWidth: 2 },
  buttonPrimary: { backgroundColor: FitAgentColors.mint, borderColor: FitAgentColors.mint },
  buttonSecondary: { backgroundColor: FitAgentColors.input, borderColor: FitAgentColors.borderStrong },
  buttonText: { color: FitAgentColors.onAccent, fontSize: 16, fontWeight: '800', lineHeight: 23, flexShrink: 1, textAlign: 'center' },
  buttonTextSecondary: { color: FitAgentColors.silver },
  pressed: { opacity: 0.8 }, hovered: { borderColor: FitAgentColors.text },
  focused: { borderColor: FitAgentColors.text, borderWidth: 2 }, disabled: { opacity: 0.42 },
});
