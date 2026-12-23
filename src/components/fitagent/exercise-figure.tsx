import { useEffect, useState } from 'react';
import { AccessibilityInfo, Image, StyleSheet, View } from 'react-native';
import { exerciseImages } from '@/constants/exercise-images';
import { useLanguage } from '@/context/language-context';

const FRAME_MS = 1100;

// Alternates the start and action drawings. With reduced motion nothing moves:
// the large figure shows both drawings and the thumbnail shows the action one.
export function ExerciseFigure({ exerciseId, name, thumbnail = false }: {
  exerciseId: string; name: string; thumbnail?: boolean;
}) {
  const { t } = useLanguage();
  const [frame, setFrame] = useState(0);
  const [still, setStill] = useState(false);
  const frames = exerciseImages[exerciseId];
  useEffect(() => {
    let active = true;
    void AccessibilityInfo.isReduceMotionEnabled().then(value => { if (active) setStill(value); });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    if (still) return;
    const timer = setInterval(() => setFrame(value => 1 - value), FRAME_MS);
    return () => clearInterval(timer);
  }, [still]);
  if (!frames) return null;
  const label = t('Hareket çizimi: {name}', { name });
  const shown = !still ? [frame] : thumbnail ? [1] : [0, 1];
  return <View style={thumbnail ? s.thumbnail : s.large} accessible accessibilityRole="image" accessibilityLabel={label}>
    {shown.map(index => <View key={index} style={thumbnail ? s.thumbnail : s.frame}>
      <Image source={frames[index]} style={s.image} resizeMode="contain" />
    </View>)}
  </View>;
}

// Sizes come from plain width and height/aspectRatio, without flex in a row,
// so the drawing cannot collapse to nothing.
const s = StyleSheet.create({
  large: { width: '100%', gap: 8, alignItems: 'center' },
  frame: { width: '100%', maxWidth: 280, aspectRatio: 4 / 3, borderRadius: 12, overflow: 'hidden' },
  thumbnail: { width: 72, height: 54, borderRadius: 8, overflow: 'hidden' },
  image: { width: '100%', height: '100%' },
});
