import React, { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Alert, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Feather } from '@expo/vector-icons';
import { fetch as expoFetch } from 'expo/fetch';
import { normalizeBaseUrl } from './chat';
import { C } from './theme';

type Provider = { id: string; kind: string; name: string; base_url: string; model: string; has_key: boolean };
type State = { active: string; presets: Record<string, string>; providers: Provider[]; id?: string; reply?: string };
type Draft = { id?: string; kind: string; name: string; base_url: string; model: string; key: string };

const KINDS: [string, string][] = [['openai', 'OpenAI'], ['anthropic', 'Anthropic'], ['gemini', 'Gemini'], ['perplexity', 'Perplexity'], ['openrouter', 'OpenRouter'], ['local', 'Locale'], ['custom', 'Altro']];

/** Which model answers. Keys are saved on the PC, not on the phone. */
export function ModelScreen({ server, onClose }: { server: string; onClose: () => void }) {
  const insets = useSafeAreaInsets();
  const [state, setState] = useState<State | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);

  const send = useCallback(async (body: object) => {
    setBusy(true);
    try {
      const response = await expoFetch(`${normalizeBaseUrl(server)}/api/providers`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      const data = await response.json() as State & { error?: string };
      if (!response.ok) throw new Error(data.error || `Request failed (HTTP ${response.status}).`);
      setState(data);
      setMessage(data.reply ? `Test reply: ${data.reply}` : '');
      return true;
    } catch (problem) {
      setMessage(problem instanceof Error ? problem.message : 'Connection error.');
      return false;
    } finally { setBusy(false); }
  }, [server]);

  useEffect(() => { void send({}); }, [send]);

  const edit = (provider?: Provider) => { setMessage(''); setDraft(provider ? { ...provider, key: '' } : { kind: 'openai', name: '', base_url: state?.presets.openai ?? '', model: '', key: '' }); };
  const save = async () => { if (await send({ action: 'save', provider: draft })) setDraft(null); };
  const remove = (provider: Provider) => Alert.alert('Delete the model?', provider.name, [
    { text: 'Cancel', style: 'cancel' },
    { text: 'Delete', style: 'destructive', onPress: () => void send({ action: 'delete', id: provider.id }) },
  ]);
  const field = (key: 'model' | 'name' | 'base_url' | 'key', placeholder: string, secure = false) => (
    <TextInput value={draft?.[key] ?? ''} onChangeText={(value) => setDraft((old) => old && { ...old, [key]: value })} placeholder={placeholder} placeholderTextColor={C.dim} style={styles.field} autoCapitalize="none" autoCorrect={false} secureTextEntry={secure} />
  );

  return (
    <Modal visible animationType="slide" onRequestClose={onClose}>
      <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <View style={[styles.header, { paddingTop: insets.top + 6 }]}>
          <Pressable onPress={draft ? () => setDraft(null) : onClose} hitSlop={10} accessibilityLabel={draft ? 'Back' : 'Close'}><Feather name={draft ? 'arrow-left' : 'x'} size={22} color={C.text} /></Pressable>
          <Text style={styles.title}>Model</Text>
          {busy ? <ActivityIndicator color={C.accent} /> : null}
        </View>
        <ScrollView contentContainerStyle={[styles.body, { paddingBottom: insets.bottom + 30 }]} keyboardShouldPersistTaps="handled">
          {message ? <Text selectable style={styles.message}>{message}</Text> : null}
          {draft ? (
            <>
              <View style={styles.kinds}>
                {KINDS.map(([kind, label]) => (
                  <Pressable key={kind} onPress={() => setDraft({ ...draft, kind, base_url: state?.presets[kind] ?? '' })} style={[styles.kind, draft.kind === kind && styles.kindOn]} accessibilityState={{ selected: draft.kind === kind }}>
                    <Text style={[styles.kindText, draft.kind === kind && styles.kindTextOn]}>{label}</Text>
                  </Pressable>
                ))}
              </View>
              {field('model', 'Exact model name')}
              {field('base_url', 'Indirizzo (https://…/v1)')}
              {field('key', draft.id ? 'Key (empty: keep the saved one)' : 'API key', true)}
              {field('name', 'Display name (optional)')}
              <Pressable onPress={() => void save()} disabled={busy || !draft.model.trim()} style={[styles.button, (busy || !draft.model.trim()) && styles.disabled]}><Text style={styles.buttonText}>Save</Text></Pressable>
              <Text style={styles.note}>The key is encrypted on the PC and never comes back to the phone. With an external provider, what you write, memory included, leaves your PC.</Text>
            </>
          ) : (
            <>
              {state?.providers.map((provider) => (
                <View key={provider.id} style={styles.row}>
                  <Pressable onPress={() => void send({ action: 'activate', id: provider.id })} style={styles.main} accessibilityState={{ selected: state.active === provider.id }}>
                    <Feather name={state.active === provider.id ? 'check-circle' : 'circle'} size={18} color={state.active === provider.id ? C.accent : C.dim} />
                    <View style={styles.texts}><Text style={styles.name}>{provider.name}</Text><Text style={styles.detail}>{provider.model}</Text></View>
                  </Pressable>
                  <Pressable onPress={() => void send({ action: 'test', id: provider.id })} hitSlop={8} accessibilityLabel={`Prova ${provider.name}`}><Feather name="play" size={17} color={C.dim} /></Pressable>
                  <Pressable onPress={() => edit(provider)} hitSlop={8} accessibilityLabel={`Edit ${provider.name}`}><Feather name="edit-2" size={16} color={C.dim} /></Pressable>
                  {provider.id !== 'locale' ? <Pressable onPress={() => remove(provider)} hitSlop={8} accessibilityLabel={`Delete ${provider.name}`}><Feather name="trash-2" size={16} color={C.dim} /></Pressable> : null}
                </View>
              ))}
              {state ? <Pressable onPress={() => edit()} style={styles.button}><Text style={styles.buttonText}>Add a model</Text></Pressable> : null}
              <Text style={styles.note}>Applies to chat, voice and Coding.</Text>
            </>
          )}
        </ScrollView>
      </KeyboardAvoidingView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: C.bg },
  header: { flexDirection: 'row', alignItems: 'center', gap: 14, paddingHorizontal: 16, paddingBottom: 12, backgroundColor: C.header },
  title: { flex: 1, color: C.text, fontSize: 17, fontWeight: '700' },
  body: { padding: 17, gap: 12 },
  note: { color: C.muted, fontSize: 13, lineHeight: 19 },
  message: { color: C.text, fontSize: 13, lineHeight: 19 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 16, paddingBottom: 12, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: C.line },
  main: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: 11 },
  texts: { flex: 1 },
  name: { color: C.text, fontSize: 14, fontWeight: '600' },
  detail: { color: C.muted, fontSize: 12 },
  kinds: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  kind: { borderRadius: 16, borderWidth: 1, borderColor: '#3a3d45', paddingHorizontal: 12, paddingVertical: 7 },
  kindOn: { backgroundColor: C.accent, borderColor: C.accent },
  kindText: { color: C.text, fontSize: 13 },
  kindTextOn: { color: '#171a10', fontWeight: '700' },
  field: { minHeight: 44, borderRadius: 12, borderWidth: 1, borderColor: '#3a3d45', backgroundColor: C.panel, color: C.text, paddingHorizontal: 12, fontSize: 14 },
  button: { minHeight: 44, borderRadius: 12, backgroundColor: C.accent, alignItems: 'center', justifyContent: 'center' },
  buttonText: { color: '#171a10', fontWeight: '700' },
  disabled: { opacity: 0.4 },
});
