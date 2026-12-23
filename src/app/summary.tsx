import { Redirect } from 'expo-router';

// The summary now lives on the home screen; old links still arrive here.
export default function SummaryScreen() {
  return <Redirect href="/" />;
}
