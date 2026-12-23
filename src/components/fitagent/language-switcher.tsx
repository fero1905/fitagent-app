import { Pressable, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useLanguage } from '@/context/language-context';
import { FitAgentColors as C } from '@/constants/fitagent-theme';

// The one app bar: name on the left, language on the right.
export function LanguageSwitcher() {
  const { language, setLanguage, t } = useLanguage();
  return <SafeAreaView edges={['top', 'left', 'right']} style={s.safe}>
    <View style={s.row}>
      <Text style={s.brand}>FitAgent</Text>
      <View style={s.switch} accessibilityLabel={t('Dil')}>
        {([{ code: 'tr', label: 'TR', name: 'Türkçe' }, { code: 'en', label: 'EN', name: 'English' }] as const).map(item => (
          <Pressable key={item.code} accessibilityRole="button" accessibilityLabel={item.name} hitSlop={6}
            accessibilityState={{ selected: language === item.code }} onPress={() => setLanguage(item.code)}
            style={({ pressed }) => [s.button, language === item.code && s.selected, pressed && { opacity: 0.75 }]}>
            <Text style={[s.text, language === item.code && s.selectedText]}>{item.label}</Text>
          </Pressable>
        ))}
      </View>
    </View>
  </SafeAreaView>;
}
const s = StyleSheet.create({
  safe: { backgroundColor: C.background },
  row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 20, paddingVertical: 8, width: '100%', maxWidth: 840, alignSelf: 'center' },
  brand: { color: C.text, fontSize: 18, fontWeight: '800' },
  switch: { flexDirection: 'row', borderRadius: 999, borderWidth: 1, borderColor: C.border, padding: 2 },
  button: { minHeight: 32, minWidth: 40, alignItems: 'center', justifyContent: 'center', borderRadius: 999 },
  selected: { backgroundColor: C.mintDark }, text: { color: C.textMuted, fontSize: 12, fontWeight: '800' }, selectedText: { color: C.onAccent },
});
