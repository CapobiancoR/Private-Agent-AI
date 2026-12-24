import React, { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Alert, Animated, Modal, Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import * as SecureStore from 'expo-secure-store';
import { Feather } from '@expo/vector-icons';
import { api } from './CodingScreen';
import type { Conversation } from './conversations';
import { C } from './theme';

export type CodingSession = { id: string; title: string; project: string; busy?: boolean; unread?: boolean; waiting?: boolean };

/** The latest Coding sessions with their status, refreshed while the menu is open. */
function useCodingSessions(server: string, visible: boolean) {
  const [sessions, setSessions] = useState<CodingSession[]>([]);
  useEffect(() => {
    if (!visible) return;
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const key = await SecureStore.getItemAsync('qwen_coding_key');
        const list = key ? (await api<{ sessions: CodingSession[] }>(server, key, 'sessions')).sessions : [];
        if (alive) setSessions(list.slice(0, 8));
      } catch { /* PC off or Coding stopped: the previous list stays */ }
      if (alive) timer = setTimeout(poll, 3000);
    };
    void poll();
    return () => { alive = false; clearTimeout(timer); };
  }, [server, visible]);
  return sessions;
}

function Status({ busy, unread, waiting }: { busy?: boolean; unread?: boolean; waiting?: boolean }) {
  if (waiting) return <Feather name="alert-circle" size={15} color={C.accent} accessibilityLabel="Waiting for your answer" />;
  if (busy) return <ActivityIndicator size="small" color={C.muted} accessibilityLabel="Sta lavorando" />;
  return unread ? <View style={styles.unread} accessibilityLabel="Unread answer" /> : null;
}

type Props = {
  server: string;
  unread: string[];
  onCodingSession: (session: CodingSession) => void;
  visible: boolean;
  conversations: Conversation[];
  activeId: string;
  busyId: string | null;
  onSelect: (id: string) => void;
  onNew: () => void;
  onDelete: (id: string) => void;
  onCoding: () => void;
  onMemory: () => void;
  onDocs: () => void;
  onLogins: () => void;
  onModel: () => void;
  onAccess: () => void;
  onSettings: () => void;
  onClose: () => void;
};

function group(updatedAt: number) {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const days = Math.ceil((today.getTime() - updatedAt) / 86400000);
  if (days <= 0) return 'Oggi';
  if (days === 1) return 'Ieri';
  if (days <= 7) return 'Ultimi 7 giorni';
  return 'Older';
}

/** Left drawer with the history, as in other chat apps. */
export function Sidebar({ server, unread, onCodingSession, visible, conversations, activeId, busyId, onSelect, onNew, onDelete, onCoding, onMemory, onDocs, onLogins, onModel, onAccess, onSettings, onClose }: Props) {
  const insets = useSafeAreaInsets();
  const width = Math.min(320, useWindowDimensions().width * 0.84);
  const [mounted, setMounted] = useState(visible);
  const progress = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    if (visible) setMounted(true);
    Animated.timing(progress, { toValue: visible ? 1 : 0, duration: 200, useNativeDriver: true })
      .start(({ finished }) => { if (finished && !visible) setMounted(false); });
  }, [visible, progress]);

  const confirmDelete = (conversation: Conversation) => Alert.alert('Deletere la conversazione?', conversation.title, [
    { text: 'Cancel', style: 'cancel' },
    { text: 'Delete', style: 'destructive', onPress: () => onDelete(conversation.id) },
  ]);

  const coding = useCodingSessions(server, visible);
  let previous = '';
  return (
    <Modal visible={mounted} transparent animationType="none" onRequestClose={onClose}>
      <Animated.View style={[styles.scrim, { opacity: progress }]}><Pressable style={StyleSheet.absoluteFill} onPress={onClose} accessibilityLabel="Close the menu" /></Animated.View>
      <Animated.View style={[styles.panel, { width, paddingTop: insets.top + 8, paddingBottom: Math.max(insets.bottom, 10), transform: [{ translateX: progress.interpolate({ inputRange: [0, 1], outputRange: [-width, 0] }) }] }]}>
        <Pressable onPress={onNew} style={({ pressed }) => [styles.newChat, pressed && styles.pressed]} accessibilityRole="button">
          <Feather name="edit" size={17} color={C.text} /><Text style={styles.newChatText}>New chat</Text>
        </Pressable>
        <Pressable onPress={onCoding} style={({ pressed }) => [styles.coding, pressed && styles.pressed]} accessibilityRole="button">
          <Feather name="code" size={17} color={C.accent} /><Text style={styles.newChatText}>Coding</Text>
        </Pressable>
        <Pressable onPress={onMemory} style={({ pressed }) => [styles.coding, styles.second, pressed && styles.pressed]} accessibilityRole="button">
          <Feather name="book-open" size={17} color={C.accent} /><Text style={styles.newChatText}>Memory</Text>
        </Pressable>
        <Pressable onPress={onDocs} style={({ pressed }) => [styles.coding, styles.second, pressed && styles.pressed]} accessibilityRole="button">
          <Feather name="database" size={17} color={C.accent} /><Text style={styles.newChatText}>Documents and bots</Text>
        </Pressable>
        <Pressable onPress={onLogins} style={({ pressed }) => [styles.coding, styles.second, pressed && styles.pressed]} accessibilityRole="button">
          <Feather name="key" size={17} color={C.accent} /><Text style={styles.newChatText}>Site logins</Text>
        </Pressable>
        <Pressable onPress={onModel} style={({ pressed }) => [styles.coding, styles.second, pressed && styles.pressed]} accessibilityRole="button">
          <Feather name="cpu" size={17} color={C.accent} /><Text style={styles.newChatText}>Model</Text>
        </Pressable>
        <Pressable onPress={onAccess} style={({ pressed }) => [styles.coding, styles.second, pressed && styles.pressed]} accessibilityRole="button">
          <Feather name="globe" size={17} color={C.accent} /><Text style={styles.newChatText}>Access and instructions</Text>
        </Pressable>
        <ScrollView style={styles.list}>
          <Text style={styles.section}>Recent chats</Text>
          {!conversations.length ? <Text style={styles.empty}>Your conversations will appear here.</Text> : null}
          {conversations.map((conversation) => {
            const heading = group(conversation.updatedAt);
            const showHeading = heading !== previous;
            previous = heading;
            return (
              <View key={conversation.id}>
                {showHeading ? <Text style={styles.heading}>{heading}</Text> : null}
                <View style={[styles.row, conversation.id === activeId && styles.activeRow]}>
                  <Pressable onPress={() => onSelect(conversation.id)} onLongPress={() => confirmDelete(conversation)} style={styles.rowMain}>
                    {conversation.bot ? <Feather name="database" size={13} color={C.dim} /> : null}
                    <Text numberOfLines={1} style={styles.title}>{conversation.title}</Text>
                    <Status busy={conversation.id === busyId} unread={unread.includes(conversation.id)} />
                  </Pressable>
                  <Pressable onPress={() => confirmDelete(conversation)} hitSlop={6} style={styles.more} accessibilityLabel={`Delete ${conversation.title}`}>
                    <Feather name="trash-2" size={14} color={C.dim} />
                  </Pressable>
                </View>
              </View>
            );
          })}
          {coding.length ? <Text style={styles.section}>Recent coding</Text> : null}
          {coding.map((item) => (
            <Pressable key={item.id} onPress={() => onCodingSession(item)} style={({ pressed }) => [styles.row, styles.codingRow, pressed && styles.pressed]}>
              <View style={styles.codingText}>
                <Text numberOfLines={1} style={styles.codingTitle}>{item.title}</Text>
                <Text numberOfLines={1} style={styles.project}>{item.waiting ? 'waiting for you' : item.project}</Text>
              </View>
              <Status busy={item.busy} unread={item.unread} waiting={item.waiting} />
            </Pressable>
          ))}
        </ScrollView>
        <Pressable onPress={onSettings} style={({ pressed }) => [styles.footer, pressed && styles.pressed]} accessibilityRole="button">
          <Feather name="settings" size={17} color={C.muted} /><Text style={styles.footerText}>Settings</Text>
        </Pressable>
      </Animated.View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  scrim: { ...StyleSheet.absoluteFill, backgroundColor: '#000a' },
  panel: { position: 'absolute', top: 0, bottom: 0, left: 0, backgroundColor: C.header, borderRightWidth: StyleSheet.hairlineWidth, borderRightColor: C.line, paddingHorizontal: 10 },
  newChat: { minHeight: 46, flexDirection: 'row', alignItems: 'center', gap: 11, paddingHorizontal: 10, borderRadius: 12, backgroundColor: C.panel2 },
  coding: { minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: 11, paddingHorizontal: 10, marginTop: 6, borderRadius: 12 },
  second: { marginTop: 0 },
  newChatText: { color: C.text, fontSize: 15, fontWeight: '600' },
  list: { flex: 1, marginTop: 6 },
  empty: { color: C.dim, fontSize: 13, padding: 10 },
  heading: { color: C.dim, fontSize: 11, fontWeight: '600', paddingHorizontal: 10, paddingTop: 14, paddingBottom: 5 },
  row: { flexDirection: 'row', alignItems: 'center', borderRadius: 10 },
  activeRow: { backgroundColor: C.panel2 },
  rowMain: { flex: 1, minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: 8, paddingLeft: 10 },
  title: { flex: 1, color: C.text, fontSize: 14 },
  unread: { width: 9, height: 9, borderRadius: 5, backgroundColor: C.accent },
  section: { color: C.muted, fontSize: 12, fontWeight: '700', textTransform: 'uppercase', paddingHorizontal: 10, paddingTop: 16 },
  codingRow: { minHeight: 48, gap: 8, paddingHorizontal: 10 },
  codingText: { flex: 1 },
  codingTitle: { color: C.text, fontSize: 14 },
  project: { color: C.dim, fontSize: 11 },
  more: { width: 36, height: 44, alignItems: 'center', justifyContent: 'center' },
  footer: { minHeight: 46, flexDirection: 'row', alignItems: 'center', gap: 11, paddingHorizontal: 10, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: C.line },
  footerText: { color: C.muted, fontSize: 14 },
  pressed: { opacity: 0.7 },
});
