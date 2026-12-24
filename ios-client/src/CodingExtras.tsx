import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Alert, Image, Keyboard, KeyboardAvoidingView, Platform, Pressable, StyleSheet, Text, TextInput, View, type KeyboardTypeOptions } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Feather } from '@expo/vector-icons';
import { C } from './theme';

export type Call = <T>(path: string, body?: object) => Promise<T>;
type Login = { name: string; site: string; username: string };

const message = (problem: unknown) => problem instanceof Error ? problem.message : 'Connection error.';

/** Logins saved on the PC. The password can only be written: it never comes back. */
export function Logins({ call }: { call: Call }) {
  const [logins, setLogins] = useState<Login[]>([]);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState({ name: '', site: '', username: '', password: '' });
  const [error, setError] = useState('');

  const send = useCallback(async (body: object) => {
    try {
      setLogins((await call<{ logins: Login[] }>('logins', body)).logins);
      setError('');
      return true;
    } catch (problem) { setError(message(problem)); return false; }
  }, [call]);

  useEffect(() => { void send({}); }, []);

  const save = async () => {
    if (await send({ action: 'save', ...form })) { setForm({ name: '', site: '', username: '', password: '' }); setAdding(false); }
  };
  const remove = (login: Login) => Alert.alert('Delete the login?', login.name, [
    { text: 'Cancel', style: 'cancel' },
    { text: 'Delete', style: 'destructive', onPress: () => void send({ action: 'delete', name: login.name }) },
  ]);
  const field = (key: keyof typeof form, placeholder: string, secure = false) => (
    <TextInput value={form[key]} onChangeText={(value) => setForm((current) => ({ ...current, [key]: value }))} placeholder={placeholder} placeholderTextColor={C.dim}
      autoCapitalize="none" autoCorrect={false} secureTextEntry={secure} style={styles.field} />
  );

  return (
    <View style={styles.section}>
      <View style={styles.row}>
        <Text style={[styles.heading, styles.flex]}>Saved logins</Text>
        <Pressable onPress={() => setAdding(!adding)} hitSlop={10} accessibilityLabel="Add login"><Feather name={adding ? 'x' : 'plus'} size={20} color={C.accent} /></Pressable>
      </View>
      <Text style={styles.note}>Saved and encrypted in the Private Agent app on the PC, never on the phone. Qwen fills them in on its own, only on the indicated site, without seeing the password. After every sign-in it asks whether to save the credentials.</Text>
      {logins.map((login) => (
        <View key={login.name} style={styles.row}>
          <View style={styles.flex}><Text style={styles.name}>{login.name}</Text><Text numberOfLines={1} style={styles.note}>{login.site} · {login.username}</Text></View>
          <Pressable onPress={() => remove(login)} hitSlop={10} accessibilityLabel={`Delete ${login.name}`}><Feather name="trash-2" size={16} color={C.dim} /></Pressable>
        </View>
      ))}
      {adding ? <>
        {field('name', 'Name, for example Apple')}
        {field('site', 'Site, for example apple.com')}
        {field('username', 'Email or username')}
        {field('password', 'Password', true)}
        <Pressable onPress={() => void save()} style={styles.primary}><Text style={styles.primaryText}>Save on the PC</Text></Pressable>
      </> : null}
      {error ? <Text style={styles.error}>{error}</Text> : null}
    </View>
  );
}

type Field = { ref: string; type: string; value: string };
type Shot = { uri?: string; url?: string; field?: Field | null };
const KEYBOARDS: Record<string, KeyboardTypeOptions> = { email: 'email-address', number: 'number-pad', tel: 'phone-pad', url: 'url' };

/** The PC's browser as if it were on the phone: the page takes the screen size, you tap, you scroll,
 *  and tapping a field opens the keyboard. Press and hold and move to drag (sliders, CAPTCHA). */
export function BrowserView({ call, onClose, request, onAnswer }: { call: Call; onClose: () => void; request?: string; onAnswer?: (done: boolean) => void }) {
  const insets = useSafeAreaInsets();
  const [uri, setUri] = useState('');
  const [url, setUrl] = useState('');
  const [address, setAddress] = useState<string | null>(null);
  const [page, setPage] = useState<{ width: number; height: number } | null>(null);
  const [visible, setVisible] = useState(0);
  const [field, setField] = useState<Field | null>(null);
  const [text, setText] = useState('');
  const [tap, setTap] = useState<{ x: number; y: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const waiting = useRef(0);
  const typing = useRef<ReturnType<typeof setTimeout> | null>(null);
  const touch = useRef({ x: 0, y: 0, at: 0 });
  const offsetRef = useRef(0);

  const apply = useCallback((shot: Shot) => {
    if (shot.uri) setUri(shot.uri);
    if (shot.url !== undefined) setUrl(shot.url);
    setError('');
  }, []);

  // Actions go one at a time, in the order you make them.
  const act = useCallback((body: object, quiet = false) => {
    waiting.current += 1;
    if (!quiet) setBusy(true);
    const next = queue.current.then(async () => {
      try { const shot = await call<Shot>('act', body); apply(shot); return shot; } catch (problem) { setError(message(problem)); return null; }
      finally { waiting.current -= 1; if (!waiting.current) setBusy(false); }
    });
    queue.current = next;
    return next;
  }, [call, apply]);

  useEffect(() => {
    if (!page) return;
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      if (!waiting.current) {
        try { const shot = await call<Shot>('screen', page); if (alive && !waiting.current) apply(shot); }
        catch (problem) { if (alive) setError(message(problem)); }
      }
      if (alive) timer = setTimeout(poll, 1500);
    };
    void poll();
    return () => { alive = false; clearTimeout(timer); };
  }, [call, page, apply]);

  const send = (value: string, submit = false) => {
    if (typing.current) { clearTimeout(typing.current); typing.current = null; }
    return field ? act({ kind: 'fill', ref: field.ref, text: value, submit, secret: field.type === 'password' }, !submit) : null;
  };
  const write = (value: string) => {
    setText(value);
    if (typing.current) clearTimeout(typing.current);
    typing.current = setTimeout(() => void send(value), 450);
  };
  const done = (submit: boolean) => {
    if (submit || typing.current) void send(text, submit);
    setField(null);
    Keyboard.dismiss();
    if (!submit) void act({ kind: 'scroll', x: 1, y: 1, dy: 0 });
  };
  // However it is closed, the page goes back to desktop size for Qwen.
  useEffect(() => () => { void call('act', { kind: 'desktop' }).catch(() => undefined); }, [call]);

  const release = async (x: number, y: number) => {
    const start = touch.current;
    const dx = x - start.x;
    const dy = y - start.y;
    const held = Date.now() - start.at;
    if (Math.abs(dx) < 10 && Math.abs(dy) < 10) {
      setTap(start);
      setTimeout(() => setTap(null), 350);
      if (typing.current) void send(text);
      const shot = await act({ kind: 'tap', x: start.x, y: start.y });
      if (shot?.field) { setField(shot.field); setText(shot.field.value); }
      else if (shot) { setField(null); Keyboard.dismiss(); }
    } else if (held > 450) void act({ kind: 'drag', x: start.x, y: start.y, toX: x, toY: y });
    else void act({ kind: 'scroll', x: start.x, y: start.y, dx: -dx * 1.5, dy: -dy * 1.5 });
  };

  // With the keyboard open the page scrolls up just enough to keep the tapped field in view.
  const offset = field && page && visible ? Math.max(0, Math.min(page.height - visible, touch.current.y - visible * 0.5)) : 0;
  offsetRef.current = offset;

  return (
    <KeyboardAvoidingView style={styles.overlay} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <View style={[styles.bar, { paddingTop: insets.top + 4 }]}>
        <Pressable onPress={onClose} hitSlop={10} accessibilityLabel="Close the browser"><Feather name="x" size={22} color={C.text} /></Pressable>
        <Pressable onPress={() => void act({ kind: 'back' })} hitSlop={10} accessibilityLabel="Pagina precedente"><Feather name="chevron-left" size={24} color={C.muted} /></Pressable>
        <TextInput value={address ?? url.replace(/^https?:\/\//, '')} onFocus={() => { setField(null); setAddress(url); }} onChangeText={setAddress} onBlur={() => setAddress(null)}
          onSubmitEditing={() => { if (address) void act({ kind: 'goto', url: address }); }} autoCapitalize="none" autoCorrect={false} keyboardType="url" returnKeyType="go" selectTextOnFocus
          placeholder="Indirizzo" placeholderTextColor={C.dim} style={styles.address} />
        <View style={styles.spinner}>{busy ? <ActivityIndicator size="small" color={C.accent} /> : null}</View>
      </View>
      {request ? <View style={styles.request}>
        <Text numberOfLines={3} style={[styles.requestText, styles.flex]}>{request}</Text>
        <Pressable onPress={() => onAnswer?.(false)} style={styles.small}><Text style={styles.keyText}>Cancel</Text></Pressable>
        <Pressable onPress={() => onAnswer?.(true)} style={[styles.small, styles.done]}><Text style={styles.primaryText}>Done</Text></Pressable>
      </View> : null}
      {error ? <Text style={styles.error}>{error}</Text> : null}
      <View style={styles.page} onLayout={(event) => {
        const { width, height } = event.nativeEvent.layout;
        setVisible(height);
        // The size is taken once, without the keyboard: that is the page size on the PC.
        setPage((current) => current || { width: Math.round(width), height: Math.round(height) });
      }}>
        {uri && page ? <View style={[styles.surface, { top: -offset, width: page.width, height: page.height }]}
          onStartShouldSetResponder={() => true}
          onResponderTerminationRequest={() => false}
          onResponderGrant={(event) => { touch.current = { x: event.nativeEvent.locationX, y: event.nativeEvent.locationY, at: Date.now() }; }}
          onResponderRelease={(event) => void release(event.nativeEvent.locationX, event.nativeEvent.locationY)}>
          <View pointerEvents="none">
            <Image source={{ uri }} fadeDuration={0} style={{ width: page.width, height: page.height }} />
            {tap ? <View style={[styles.tap, { left: tap.x - 18, top: tap.y - 18 }]} /> : null}
          </View>
        </View> : !error ? <ActivityIndicator color={C.accent} style={styles.loading} /> : null}
      </View>
      {field ? <View style={styles.typing}>
        <TextInput key={field.ref} autoFocus value={text} onChangeText={write} secureTextEntry={field.type === 'password'} keyboardType={KEYBOARDS[field.type] || 'default'}
          autoCapitalize="none" autoCorrect={false} returnKeyType="go" onSubmitEditing={() => done(true)} placeholder="Type in the field" placeholderTextColor={C.dim} style={[styles.field, styles.flex]} />
        <Pressable onPress={() => done(false)} style={styles.send}><Text style={styles.primaryText}>Fine</Text></Pressable>
      </View> : <View style={{ height: insets.bottom }} />}
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  section: { gap: 10, marginTop: 6 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 9 },
  flex: { flex: 1 },
  heading: { color: C.text, fontSize: 17, fontWeight: '700' },
  name: { color: C.text, fontSize: 14 },
  note: { color: C.muted, fontSize: 12, lineHeight: 17 },
  field: { minHeight: 44, borderRadius: 12, borderWidth: 1, borderColor: '#3a3d45', backgroundColor: C.panel, color: C.text, paddingHorizontal: 12, fontSize: 14 },
  primary: { minHeight: 44, borderRadius: 12, backgroundColor: C.accent, alignItems: 'center', justifyContent: 'center' },
  primaryText: { color: '#171a10', fontSize: 13, fontWeight: '700' },
  error: { color: C.fail, fontSize: 12, paddingHorizontal: 4, paddingVertical: 6 },
  overlay: { ...StyleSheet.absoluteFill, backgroundColor: C.bg },
  bar: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 12, paddingBottom: 8, backgroundColor: C.header },
  address: { flex: 1, height: 36, borderRadius: 10, backgroundColor: C.panel, color: C.text, paddingHorizontal: 11, fontSize: 13 },
  spinner: { width: 22, alignItems: 'center' },
  loading: { marginTop: 40 },
  page: { flex: 1, overflow: 'hidden', backgroundColor: C.bg },
  surface: { position: 'absolute', left: 0 },
  tap: { position: 'absolute', width: 36, height: 36, borderRadius: 18, borderWidth: 2, borderColor: '#4a7cff', backgroundColor: '#4a7cff44' },
  typing: { flexDirection: 'row', alignItems: 'center', gap: 9, padding: 8, backgroundColor: C.header },
  send: { height: 44, paddingHorizontal: 16, borderRadius: 12, backgroundColor: C.accent, alignItems: 'center', justifyContent: 'center' },
  small: { height: 36, paddingHorizontal: 13, borderRadius: 10, backgroundColor: C.panel2, alignItems: 'center', justifyContent: 'center' },
  keyText: { color: C.text, fontSize: 12 },
  done: { backgroundColor: C.accent },
  request: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 12, paddingVertical: 9, borderBottomWidth: 1, borderColor: C.accent, backgroundColor: C.panel },
  requestText: { color: C.text, fontSize: 12, lineHeight: 17 },
});
