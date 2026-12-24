import { AppState, Platform } from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import ChatNotify from '../modules/chat-notify';

/** The answer in progress, saved on the phone so it can be resumed even after the app is closed. */
export type PendingTurn = { conversation: string; turn: string };

const KEY = 'qwen_pending_turn';

export const savePending = (value: PendingTurn) => AsyncStorage.setItem(KEY, JSON.stringify(value));
export const clearPending = () => AsyncStorage.removeItem(KEY);
export async function loadPending(): Promise<PendingTurn | null> {
  const saved = await AsyncStorage.getItem(KEY);
  return saved ? JSON.parse(saved) as PendingTurn : null;
}

/** true when the PC sends the push: the local notification would be a duplicate. */
let pushActive = false;

/** Gives the PC the phone's token; repeat on every launch (the token can change). */
export async function registerDevice(server: string) {
  if (Platform.OS === 'web') return;
  if (!(await ChatNotify.requestPermission())) return;
  const token = await ChatNotify.deviceToken();
  if (!token) return;
  const response = await fetch(`${server.replace(/\/+$/, '')}/api/devices`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token }) });
  if (response.ok) pushActive = !!(await response.json()).push;
}

/**
 * For the duration of an answer: when leaving, iOS is asked for extra time; when coming back, the connection is closed
 * (it may have been left hanging) so that it reopens from where it had got to.
 */
export function watchTurn() {
  let current: AbortController | null = null;
  let left = false;
  const native = Platform.OS !== 'web';
  if (native) void ChatNotify.requestPermission().catch(() => false);
  const subscription = AppState.addEventListener('change', (state) => {
    if (state === 'background') {
      left = true;
      if (native) void ChatNotify.beginBackground().catch(() => undefined);
    } else if (state === 'active') {
      if (native) void ChatNotify.endBackground().catch(() => undefined);
      if (left && native) current?.abort();
      left = false;
    }
  });
  return {
    attempt: () => (current = new AbortController()),
    pause: () => new Promise<void>((resolve) => {
      const retry = () => setTimeout(resolve, 1000);
      if (AppState.currentState === 'active') { retry(); return; }
      const wait = AppState.addEventListener('change', (state) => { if (state === 'active') { wait.remove(); retry(); } });
    }),
    finish: async (body: string) => {
      subscription.remove();
      if (!native) return;
      if (!pushActive) await ChatNotify.notify('Private Agent', body).catch(() => undefined);
      await ChatNotify.endBackground().catch(() => undefined);
    },
  };
}
