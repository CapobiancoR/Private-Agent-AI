import AsyncStorage from '@react-native-async-storage/async-storage';
import { fetch as expoFetch } from 'expo/fetch';
import { ChatMessage, normalizeBaseUrl } from './chat';

/** `titledAt` is the number of messages the current title was generated from (0: provisional title). */
export type Conversation = { id: string; title: string; updatedAt: number; titledAt: number; bot?: { id: string; name: string } };

const INDEX_KEY = 'qwen_conversations_v1';
const OLD_HISTORY_KEY = 'qwen_chat_history_v1';
const chatKey = (id: string) => `qwen_chat_${id}`;

export const provisionalTitle = (text: string) => {
  const line = text.replace(/\s+/g, ' ').trim();
  return line.length > 40 ? `${line.slice(0, 39).trimEnd()}…` : line;
};

export async function loadMessages(id: string): Promise<ChatMessage[]> {
  const saved = await AsyncStorage.getItem(chatKey(id));
  return saved ? JSON.parse(saved) as ChatMessage[] : [];
}

export const saveMessages = (id: string, messages: ChatMessage[]) => AsyncStorage.setItem(chatKey(id), JSON.stringify(messages));
export const deleteMessages = (id: string) => AsyncStorage.removeItem(chatKey(id));
export const saveIndex = (list: Conversation[]) => AsyncStorage.setItem(INDEX_KEY, JSON.stringify(list));

/** The list of conversations, newest first. The single chat of earlier versions becomes the first one. */
export async function loadIndex(): Promise<Conversation[]> {
  const saved = await AsyncStorage.getItem(INDEX_KEY);
  if (saved) return (JSON.parse(saved) as Conversation[]).sort((a, b) => b.updatedAt - a.updatedAt);
  const old = await AsyncStorage.getItem(OLD_HISTORY_KEY);
  const messages = old ? JSON.parse(old) as ChatMessage[] : [];
  if (!messages.length) return [];
  const first: Conversation = { id: `${Date.now()}-old`, title: provisionalTitle(messages[0].content), updatedAt: Date.now(), titledAt: 0 };
  await saveMessages(first.id, messages);
  await saveIndex([first]);
  await AsyncStorage.removeItem(OLD_HISTORY_KEY);
  return [first];
}

export async function requestTitle(baseUrl: string, messages: ChatMessage[]): Promise<string> {
  const response = await expoFetch(`${normalizeBaseUrl(baseUrl)}/api/title`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ messages: messages.slice(-8) }),
  });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return ((await response.json()) as { title?: string }).title || '';
}
