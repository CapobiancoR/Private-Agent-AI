import React, { useCallback, useEffect, useState } from 'react';
import { KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Feather } from '@expo/vector-icons';
import { memory, type Fact } from './memory';
import { C } from './theme';

/** What Qwen knows about you: you can see it, correct it, delete it. */
export function MemoryScreen({ server, onClose }: { server: string; onClose: () => void }) {
  const insets = useSafeAreaInsets();
  const [facts, setFacts] = useState<Fact[] | null>(null);
  const [text, setText] = useState('');
  const [error, setError] = useState('');

  const send = useCallback(async (body: object) => {
    try { setFacts(await memory(server, body)); setError(''); } catch (problem) { setError(problem instanceof Error ? problem.message : 'Connection error.'); }
  }, [server]);

  useEffect(() => { void send({}); }, [send]);

  return (
    <Modal visible animationType="slide" onRequestClose={onClose}>
      <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <View style={[styles.header, { paddingTop: insets.top + 6 }]}>
          <Pressable onPress={onClose} hitSlop={10} accessibilityLabel="Close"><Feather name="x" size={22} color={C.text} /></Pressable>
          <Text style={styles.title}>Memory</Text>
        </View>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          <Text style={styles.note}>Qwen learns from what you write or say, when it is idle, and uses it in every chat and in Coding. It stays on your PC.</Text>
          {error ? <Text style={styles.error}>{error}</Text> : null}
          {facts && !facts.length ? <Text style={styles.note}>Nothing yet.</Text> : null}
          {facts?.map((fact) => (
            <View key={fact.id} style={styles.row}>
              <Text selectable style={styles.fact}>{fact.text}</Text>
              <Pressable onPress={() => void send({ action: 'delete', id: fact.id })} hitSlop={10} accessibilityLabel={`Dimentica: ${fact.text}`}><Feather name="trash-2" size={16} color={C.dim} /></Pressable>
            </View>
          ))}
        </ScrollView>
        <View style={[styles.composer, { paddingBottom: Math.max(insets.bottom, 10) }]}>
          <TextInput value={text} onChangeText={setText} placeholder="Add something to remember" placeholderTextColor={C.dim} style={styles.field} multiline maxLength={300} />
          <Pressable onPress={() => { const value = text.trim(); setText(''); void send({ action: 'add', text: value }); }} disabled={!text.trim()} style={[styles.add, !text.trim() && styles.disabled]} accessibilityLabel="Add"><Feather name="plus" size={20} color="#171a10" /></Pressable>
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: C.bg },
  header: { flexDirection: 'row', alignItems: 'center', gap: 14, paddingHorizontal: 16, paddingBottom: 12, backgroundColor: C.header },
  title: { color: C.text, fontSize: 17, fontWeight: '700' },
  body: { padding: 17, gap: 12 },
  note: { color: C.muted, fontSize: 13, lineHeight: 19 },
  error: { color: C.fail, fontSize: 12 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingBottom: 11, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: C.line },
  fact: { flex: 1, color: C.text, fontSize: 14, lineHeight: 20 },
  composer: { flexDirection: 'row', alignItems: 'flex-end', gap: 9, paddingHorizontal: 13, paddingTop: 9 },
  field: { flex: 1, minHeight: 44, maxHeight: 110, borderRadius: 12, borderWidth: 1, borderColor: '#3a3d45', backgroundColor: C.panel, color: C.text, paddingHorizontal: 12, paddingTop: 12, fontSize: 14 },
  add: { width: 44, height: 44, borderRadius: 12, backgroundColor: C.accent, alignItems: 'center', justifyContent: 'center' },
  disabled: { opacity: 0.4 },
});
