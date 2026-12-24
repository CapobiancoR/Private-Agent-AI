import React, { useCallback, useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import * as SecureStore from 'expo-secure-store';
import type { Call } from './CodingExtras';
import { C } from './theme';

// Phone secret for approving administrator commands: in the keychain, read only after Face ID/passcode.
const SECRET = 'qwen_admin_secret';
const GUARDED = { requireAuthentication: true, authenticationPrompt: 'Approve an administrator command on the PC' };
type Pending = { id: string; command: string; cwd: string; who: string };

export function AdminApproval({ call }: { call: Call }) {
  const [waiting, setWaiting] = useState(0);
  const [online, setOnline] = useState(false);
  const [items, setItems] = useState<Pending[] | null>(null);
  const [secret, setSecret] = useState('');
  const [message, setMessage] = useState('');
  const [pairing, setPairing] = useState(false);

  // Only the count: the command is read after Face ID.
  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try { const r = await call<any>('elevations', {}) as { count: number }; if (alive) { setWaiting(r.count); setOnline(true); } } catch { if (alive) { setWaiting(0); setOnline(false); } }
    };
    void tick();
    const timer = setInterval(tick, 2500);
    return () => { alive = false; clearInterval(timer); };
  }, [call]);

  const open = useCallback(async () => {
    setMessage('');
    try {
      const saved = await SecureStore.getItemAsync(SECRET, GUARDED);
      if (!saved) { setPairing(true); return; }
      setSecret(saved);
      const r = await call<any>('elevations', { secret: saved }) as { items: Pending[] };
      setItems(r.items);
    } catch (problem) { setMessage(problem instanceof Error ? problem.message : 'Error.'); }
  }, [call]);

  const decide = async (item: Pending, allow: boolean) => {
    try {
      // Sends back the command you see: if it changed on the PC, it is not executed.
      await call<any>('elevate', { secret, id: item.id, allow, command: item.command });
      setItems((current) => (current || []).filter((entry) => entry.id !== item.id));
    } catch (problem) { setMessage(problem instanceof Error ? problem.message : 'Error.'); }
  };

  const save = async () => {
    const value = secret.trim();
    if (value.length < 8) return;
    await SecureStore.setItemAsync(SECRET, value, GUARDED);
    setPairing(false);
    setSecret('');
    setMessage('Code saved. Tap again to see the requests.');
  };

  if (pairing) {
    return (
      <View style={styles.box}>
        <Text style={styles.title}>Pair the phone for administrator commands</Text>
        <Text style={styles.note}>Paste the code shown on the PC by install-elevate.ps1. It stays in the keychain, behind Face ID.</Text>
        <TextInput style={styles.input} value={secret} onChangeText={setSecret} autoCapitalize="none" autoCorrect={false} secureTextEntry placeholder="Codice amministratore" placeholderTextColor={C.muted} />
        <Pressable onPress={() => void save()} style={styles.allow}><Text style={styles.allowText}>Save</Text></Pressable>
      </View>
    );
  }
  if (items) {
    return (
      <View style={{ gap: 10 }}>
        {items.map((item) => (
          <View key={item.id} style={styles.box}>
            <Text style={styles.title}>Run as ADMINISTRATOR on the PC?</Text>
            <Text selectable style={styles.code}>{item.command}</Text>
            {item.cwd ? <Text style={styles.note}>In: {item.cwd}</Text> : null}
            <View style={styles.row}>
              <Pressable onPress={() => void decide(item, false)} style={styles.deny}><Text style={styles.denyText}>No</Text></Pressable>
              <Pressable onPress={() => void decide(item, true)} style={styles.allow}><Text style={styles.allowText}>Run as admin</Text></Pressable>
            </View>
          </View>
        ))}
        {!items.length ? <Text style={styles.note}>No pending requests.</Text> : null}
        <Pressable onPress={() => { setItems(null); setSecret(''); }}><Text style={styles.note}>Close</Text></Pressable>
        {message ? <Text style={styles.note}>{message}</Text> : null}
      </View>
    );
  }
  if (!online) return null;
  return (
    <Pressable onPress={() => void open()} style={styles.box}>
      <Text style={styles.title}>{waiting ? `Administrator request waiting (${waiting})` : 'Administrator: no requests'}</Text>
      <Text style={styles.note}>{message || (waiting ? 'Tap to see the exact command and approve with Face ID.' : 'Tap to pair the phone or check.')}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  box: { gap: 10, padding: 13, borderRadius: 14, borderWidth: 1, borderColor: '#d9534f', backgroundColor: C.panel },
  title: { color: C.text, fontSize: 14, fontWeight: '700' },
  note: { color: C.muted, fontSize: 12 },
  code: { color: '#e5e9d8', backgroundColor: '#0b0c0e', borderRadius: 10, padding: 10, fontSize: 12 },
  input: { color: C.text, borderWidth: 1, borderColor: C.muted, borderRadius: 10, padding: 10 },
  row: { flexDirection: 'row', gap: 10 },
  deny: { flex: 1, padding: 12, borderRadius: 10, borderWidth: 1, borderColor: C.muted, alignItems: 'center' },
  denyText: { color: C.text, fontWeight: '600' },
  allow: { flex: 1, padding: 12, borderRadius: 10, backgroundColor: '#d9534f', alignItems: 'center' },
  allowText: { color: '#fff', fontWeight: '700' },
});
