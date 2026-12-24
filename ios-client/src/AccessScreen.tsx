import React, { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Alert, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Feather } from '@expo/vector-icons';
import * as SecureStore from 'expo-secure-store';
import { fetch as expoFetch } from 'expo/fetch';
import { normalizeBaseUrl } from './chat';
import instructions from './instructions.json';
import { C } from './theme';

type Device = { code: string; name: string; approved: boolean };
type State = { mode: string; hostname: string; has_token: boolean; email: string; client_ids: string[]; remote_coding: boolean; devices: Device[]; running: boolean; cloudflared: boolean };

/** How to reach the server, with instructions (readable even without a connection). */
export function AccessScreen({ server, onClose }: { server: string; onClose: () => void }) {
  const insets = useSafeAreaInsets();
  const [tab, setTab] = useState<'setup' | 'help'>('setup');
  const [state, setState] = useState<State | null>(null);
  const [form, setForm] = useState({ mode: 'tailscale', hostname: '', tunnel_token: '', email: '', ids: '' });
  const [key, setKey] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);

  const send = useCallback(async (body: { action?: string; [name: string]: unknown }, code: string) => {
    setBusy(true);
    try {
      const response = await expoFetch(`${normalizeBaseUrl(server)}/api/access`, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Coding-Key': code }, body: JSON.stringify(body) });
      const data = await response.json() as State & { error?: string };
      if (!response.ok) throw new Error(data.error || `Request failed (HTTP ${response.status}).`);
      setState(data);
      setForm({ mode: data.mode, hostname: data.hostname, tunnel_token: '', email: data.email, ids: data.client_ids.join('\n') });
      setMessage(body.action ? 'Saved.' : '');
      if (body.action) await SecureStore.setItemAsync('qwen_coding_key', code);
    } catch (problem) {
      setMessage(problem instanceof Error ? problem.message : 'Connection error.');
    } finally { setBusy(false); }
  }, [server]);

  useEffect(() => {
    SecureStore.getItemAsync('qwen_coding_key').then((saved) => setKey(saved || '')).catch(() => {});
    void send({}, '');
  }, [send]);

  const save = () => {
    const body = { action: 'save', mode: form.mode, hostname: form.hostname, tunnel_token: form.tunnel_token, email: form.email, client_ids: form.ids.split(/\s+/) };
    if (form.mode === 'cloudflare' && state?.mode !== 'cloudflare') {
      Alert.alert('Open the computer to the Internet?', 'Anyone who gets past the sign-in can use your computer.', [{ text: 'Cancel', style: 'cancel' }, { text: 'Turn on', style: 'destructive', onPress: () => void send(body, key) }]);
    } else void send(body, key);
  };
  const field = (name: 'hostname' | 'tunnel_token' | 'email' | 'ids', placeholder: string, extra: object = {}) => (
    <TextInput value={form[name]} onChangeText={(value) => setForm((old) => ({ ...old, [name]: value }))} placeholder={placeholder} placeholderTextColor={C.dim} style={styles.field} autoCapitalize="none" autoCorrect={false} {...extra} />
  );
  const choice = (value: string, label: string, current: string, pick: () => void) => (
    <Pressable key={value} onPress={pick} style={[styles.chip, current === value && styles.chipOn]} accessibilityState={{ selected: current === value }}>
      <Text style={[styles.chipText, current === value && styles.chipTextOn]}>{label}</Text>
    </Pressable>
  );

  return (
    <Modal visible animationType="slide" onRequestClose={onClose}>
      <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <View style={[styles.header, { paddingTop: insets.top + 6 }]}>
          <Pressable onPress={onClose} hitSlop={10} accessibilityLabel="Close"><Feather name="x" size={22} color={C.text} /></Pressable>
          <Text style={styles.title}>Access</Text>
          {busy ? <ActivityIndicator color={C.accent} /> : null}
        </View>
        <View style={styles.tabs}>
          {choice('setup', 'Configurazione', tab, () => setTab('setup'))}
          {choice('help', 'Istruzioni', tab, () => setTab('help'))}
        </View>
        <ScrollView contentContainerStyle={[styles.body, { paddingBottom: insets.bottom + 30 }]} keyboardShouldPersistTaps="handled">
          {tab === 'help' ? instructions.map((part) => (
            <View key={part.title} style={styles.part}>
              <Text style={styles.heading}>{part.title}</Text>
              <Text style={styles.text}>{part.intro}</Text>
              {part.note ? <Text style={styles.note}>{part.note}</Text> : null}
              {part.steps.map((step, index) => <Text key={step} selectable style={styles.text}>{index + 1}. {step}</Text>)}
            </View>
          )) : (
            <>
              {message ? <Text style={styles.text}>{message}</Text> : null}
              <View style={styles.tabsInline}>
                {choice('tailscale', 'Solo Tailscale', form.mode, () => setForm({ ...form, mode: 'tailscale' }))}
                {choice('cloudflare', 'Also Cloudflare', form.mode, () => setForm({ ...form, mode: 'cloudflare' }))}
              </View>
              {form.mode === 'cloudflare' ? (
                <>
                  <Text style={styles.note}>The app does not support Google sign-in yet: for now use Tailscale away from home.</Text>
                  {field('hostname', 'agent.tuodominio.com')}
                  {field('tunnel_token', state?.has_token ? 'Token saved (empty: keep the current one)' : 'Tunnel token', { secureTextEntry: true })}
                  {field('email', 'Your Google address', { keyboardType: 'email-address' })}
                  {field('ids', 'Google client IDs, one per line', { multiline: true })}
                </>
              ) : <Text style={styles.note}>The computer is reachable only from your own devices. This is the default.</Text>}
              <TextInput value={key} onChangeText={setKey} placeholder="Coding code (to save)" placeholderTextColor={C.dim} style={styles.field} autoCapitalize="characters" autoCorrect={false} secureTextEntry />
              <Pressable onPress={save} disabled={busy || !key.trim() || !state} style={[styles.button, (busy || !key.trim() || !state) && styles.disabled]}><Text style={styles.buttonText}>Save</Text></Pressable>
              {state && state.mode === 'cloudflare' ? (
                <>
                  <Text style={styles.note}>{state.cloudflared ? `Tunnel ${state.running ? 'on' : 'off'}.` : 'cloudflared is missing on the computer.'}</Text>
                  <Pressable onPress={() => void send({ action: 'coding', on: !state.remote_coding }, key)} style={styles.outline}><Text style={styles.text}>{state.remote_coding ? 'Spegni Coding da fuori' : 'Accendi Coding da fuori'}</Text></Pressable>
                </>
              ) : null}
              {state?.devices.map((device) => (
                <View key={device.code} style={styles.row}>
                  <Text style={[styles.text, styles.grow]}>{device.name} · {device.code} · {device.approved ? 'approved' : 'waiting'}</Text>
                  {!device.approved ? <Pressable onPress={() => void send({ action: 'approve', code: device.code }, key)} hitSlop={8} accessibilityLabel={`Approva ${device.name}`}><Feather name="check" size={18} color={C.accent} /></Pressable> : null}
                  <Pressable onPress={() => void send({ action: 'revoke', code: device.code }, key)} hitSlop={8} accessibilityLabel={`Remove ${device.name}`}><Feather name="trash-2" size={16} color={C.dim} /></Pressable>
                </View>
              ))}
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
  tabs: { flexDirection: 'row', gap: 8, paddingHorizontal: 17, paddingTop: 13 },
  tabsInline: { flexDirection: 'row', gap: 8 },
  body: { padding: 17, gap: 12 },
  part: { gap: 9, marginBottom: 14 },
  heading: { color: C.text, fontSize: 16, fontWeight: '700' },
  text: { color: C.text, fontSize: 14, lineHeight: 20 },
  note: { color: C.muted, fontSize: 13, lineHeight: 19 },
  chip: { borderRadius: 16, borderWidth: 1, borderColor: '#3a3d45', paddingHorizontal: 13, paddingVertical: 8 },
  chipOn: { backgroundColor: C.accent, borderColor: C.accent },
  chipText: { color: C.text, fontSize: 13 },
  chipTextOn: { color: '#171a10', fontWeight: '700' },
  field: { minHeight: 44, borderRadius: 12, borderWidth: 1, borderColor: '#3a3d45', backgroundColor: C.panel, color: C.text, paddingHorizontal: 12, paddingVertical: 10, fontSize: 14 },
  button: { minHeight: 44, borderRadius: 12, backgroundColor: C.accent, alignItems: 'center', justifyContent: 'center' },
  buttonText: { color: '#171a10', fontWeight: '700' },
  outline: { minHeight: 42, borderRadius: 12, borderWidth: 1, borderColor: '#3a3d45', alignItems: 'center', justifyContent: 'center' },
  disabled: { opacity: 0.4 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 14 },
  grow: { flex: 1 },
});
