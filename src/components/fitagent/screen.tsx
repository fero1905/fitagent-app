import type { ReactNode } from 'react';
import {
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  StyleSheet,
  View,
  type StyleProp,
  type ViewStyle,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { FitAgentColors } from '@/constants/fitagent-theme';

type ScreenProps = {
  children: ReactNode;
  contentKey?: string | number;
  footer?: ReactNode;
  scroll?: boolean;
  contentStyle?: StyleProp<ViewStyle>;
  edges?: ('top' | 'right' | 'bottom' | 'left')[];
};

export function FitAgentScreen({
  children,
  scroll = true,
  contentStyle,
  contentKey,
  footer,
  edges = ['right', 'bottom', 'left'],
}: ScreenProps) {
  const inner = scroll ? (
    <ScrollView key={contentKey}
      keyboardShouldPersistTaps="handled"
      keyboardDismissMode="on-drag"
      showsVerticalScrollIndicator={false}
      contentContainerStyle={[styles.content, contentStyle]}>
      {children}
    </ScrollView>
  ) : (
    <View style={[styles.fill, contentStyle]}>{children}</View>
  );

  return (
    <SafeAreaView style={styles.safe} edges={edges}>
      <KeyboardAvoidingView
        style={styles.fill}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        {inner}
        {footer ? <View style={styles.footer}>{footer}</View> : null}
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: {
    flex: 1,
    backgroundColor: FitAgentColors.background,
  },
  fill: {
    flex: 1,
    backgroundColor: FitAgentColors.background,
  },
  footer: { width: '100%', maxWidth: 840, alignSelf: 'center', paddingHorizontal: 20,
    paddingVertical: 12, gap: 10, backgroundColor: FitAgentColors.background,
    borderTopWidth: 1, borderColor: FitAgentColors.border },
  content: {
    flexGrow: 1,
    paddingHorizontal: 20,
    paddingTop: 12,
    paddingBottom: 40,
    gap: 16,
    maxWidth: 840,
    width: '100%',
    alignSelf: 'center',
  },
});
