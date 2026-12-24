import React, { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Feather } from '@expo/vector-icons';
import * as SecureStore from 'expo-secure-store';
import { api } from './CodingScreen';
import { Logins, type Call } from './CodingExtras';
import { C } from './theme';

const KEY = 'qwen_coding_key';

/** Website logins, reachable from the menu: the coding agent uses them on its own (or asks you) without you retyping them. */
export function LoginsScreen({ server, onClose }: { server: string; onClose: () => void }) {
  const insets = useSafeAreaInsets();
  const [key, setKey] = useState<string | null>(null);
  const [draft, setDraft] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => { SecureStore.getItemAsync(KEY).then((saved) => setKey(saved || '')).catch(() => setKey('')); }, []);
  const call = useCallback<Call>((path, body = {}) => api(server, key || '', path, body), [server, key]);

  const enter = async () => {
    const code = draft.trim().toUpperCase();
    setBusy(true);
    try {
      await api(server, code, 'logins', {});
      await SecureStore.setItemAsync(KEY, code);
      setKey(code); setDraft(''); setError('');
    } catch (problem) { setError(problem instanceof Error ? problem.message : 'Connection error.'); }
    setBusy(false);
  };

  return (
    <Modal visible animationType="slide" onRequestClose={onClose}>
      <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <View style={[styles.header, { paddingTop: insets.top + 6 }]}>
          <Pressable onPress={onClose} hitSlop={10} accessibilityLabel="Close"><Feather name="x" size={22} color={C.text} /></Pressable>
          <Text style={styles.title}>Site logins</Text>
        </View>
        {key === null ? <ActivityIndicator color={C.accent} style={styles.loading} /> : !key ? (
          <View style={styles.body}>
            <Text style={styles.note}>Enter the Coding code (coding-state\app.pass file on the PC) to manage the saved logins.</Text>
            <TextInput value={draft} onChangeText={setDraft} autoCapitalize="characters" autoCorrect={false} secureTextEntry placeholder="Codice" placeholderTextColor={C.dim} style={styles.field} onSubmitEditing={() => void enter()} />
            {error ? <Text style={styles.error}>{error}</Text> : null}
            <Pressable onPress={() => void enter()} disabled={!draft.trim() || busy} style={[styles.primary, (!draft.trim() || busy) && styles.disabled]}><Text style={styles.primaryText}>{busy ? 'Controllo…' : 'Entra'}</Text></Pressable>
          </View>
        ) : (
          <ScrollView contentContainerStyle={[styles.body, { paddingBottom: insets.bottom + 30 }]} keyboardShouldPersistTaps="handled">
            <Logins call={call} />
          </ScrollView>
        )}
      </KeyboardAvoidingView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: C.bg },
  header: { flexDirection: 'row', alignItems: 'center', gap: 14, paddingHorizontal: 16, paddingBottom: 12, backgroundColor: C.header },
  title: { flex: 1, color: C.text, fontSize: 17, fontWeight: '700' },
  loading: { marginTop: 40 },
  body: { padding: 17, gap: 12 },
  note: { color: C.muted, fontSize: 13, lineHeight: 19 },
  error: { color: C.fail, fontSize: 13 },
  field: { minHeight: 44, borderRadius: 12, borderWidth: 1, borderColor: '#3a3d45', backgroundColor: C.panel2, color: C.text, paddingHorizontal: 12, paddingVertical: 10, fontSize: 14 },
  primary: { minHeight: 44, borderRadius: 11, backgroundColor: C.accent, alignItems: 'center', justifyContent: 'center' },
  primaryText: { color: '#171a10', fontWeight: '700', fontSize: 14 },
  disabled: { opacity: 0.4 },
});
