import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Alert, Image, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View, type ScrollViewInstance } from 'react-native';
import * as SecureStore from 'expo-secure-store';
import { fetch as expoFetch } from 'expo/fetch';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Feather } from '@expo/vector-icons';
import Markdown from 'react-native-markdown-display';
import { normalizeBaseUrl } from './chat';
import { useDictation } from './dictation';
import { AdminApproval } from './AdminApproval';
import { BrowserView, Logins, type Call } from './CodingExtras';
import { C } from './theme';

const KEY = 'qwen_coding_key';

type Session = { id: string; title: string; project: string; updated: number };
type Item = { id: string; kind: 'user' | 'text' | 'tool' | 'error' | 'reasoning'; text?: string; name?: string; label?: string; status?: string; output?: string; image?: string };
type Permission = { id: string; action: string; resources: string[]; folder?: string | null };
type Mode = 'manuale' | 'auto' | 'libera';
const MODES: { id: Mode; label: string; note: string }[] = [
  { id: 'manuale', label: 'Manual', note: 'Every action waits for your yes.' },
  { id: 'auto', label: 'Auto', note: 'Never asks; rejects destructive actions on its own.' },
  { id: 'libera', label: 'No confirmations', note: 'Also approves critical actions, even with the app closed.' },
];
type Live = { title: string; detail: string; note: string; seconds: number; total: number };
type State = { browser?: boolean; live?: Live | null; mode: Mode; busy: boolean; items: Item[]; permissions: Permission[] };

const ACTIONS: Record<string, string> = {
  shell: 'Run this command on the PC?',
  external_directory: 'Leave the project folder?',
  edit: 'Modify this configuration file?',
  web_browser_navigate: 'Open this site in the browser?',
  web_browser_click: 'Click this element?',
  web_browser_type: 'Type this text in the browser?',
  web_browser_fill_form: 'Fill in this form?',
  web_browser_press_key: 'Press this key in the browser?',
  web_login: 'Enter this login on the page?',
  web_login_save: 'Save these credentials on the PC?',
  web_ask_user: 'Your turn in the browser',
  read: 'Read this restricted file?',
  webfetch: 'Open this web page?',
  websearch: 'Search the web?',
};

class CodingError extends Error {
  constructor(message: string, readonly status: number) { super(message); }
}

export async function api<T>(server: string, key: string, path: string, body: object = {}): Promise<T> {
  const response = await expoFetch(`${normalizeBaseUrl(server)}/api/coding/${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Coding-Key': key },
    body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({})) as { error?: string };
  if (!response.ok) throw new CodingError(data.error || `Request failed (HTTP ${response.status}).`, response.status);
  return data as T;
}

export function CodingScreen({ server, markdown, initial, onClose }: { server: string; markdown: object; initial?: { id: string; title: string; project: string } | null; onClose: () => void }) {
  const insets = useSafeAreaInsets();
  const [key, setKey] = useState<string | null>(null);
  const [draftKey, setDraftKey] = useState('');
  const [projects, setProjects] = useState<string[]>([]);
  const [project, setProject] = useState('');
  const [newProject, setNewProject] = useState('');
  const [sessions, setSessions] = useState<Session[]>([]);
  const [session, setSession] = useState<{ id: string; title: string; project: string } | null>(initial || null);
  const [state, setState] = useState<State | null>(null);
  const [input, setInput] = useState('');
  const [error, setError] = useState('');
  const [working, setWorking] = useState(false);
  const { dictation, micLevel, startDictation, endDictation } = useDictation(server, input, setInput);
  const scrollRef = useRef<ScrollViewInstance | null>(null);
  const [browser, setBrowser] = useState(false);
  const call = useCallback<Call>((path, body = {}) => api(server, key || '', path, body), [server, key]);

  useEffect(() => { SecureStore.getItemAsync(KEY).then((saved) => setKey(saved || '')).catch(() => setKey('')); }, []);

  const fail = useCallback((problem: unknown) => {
    // A wrong code goes back to the code screen; anything else stays where it is.
    if (problem instanceof CodingError && problem.status === 401) { setKey(''); void SecureStore.deleteItemAsync(KEY); }
    setError(problem instanceof Error ? problem.message : 'Connection error.');
  }, []);

  const loadHome = useCallback(async (code: string) => {
    const [folders, list] = await Promise.all([
      api<{ projects: string[] }>(server, code, 'projects'),
      api<{ sessions: Session[] }>(server, code, 'sessions'),
    ]);
    setProjects(folders.projects);
    setProject((current) => folders.projects.includes(current) ? current : folders.projects[0] || '');
    setSessions(list.sessions);
    setError('');
  }, [server]);

  useEffect(() => { if (key && !session) loadHome(key).catch(fail); }, [key, session, loadHome, fail]);

  // Follow the open session. The work runs on the PC, so closing this screen does not stop it.
  const refresh = useRef<() => void>(() => undefined);
  useEffect(() => {
    if (!key || !session) return;
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      clearTimeout(timer);
      let delay = 3000;
      try {
        const next = await api<State>(server, key, 'state', { session: session.id });
        if (!alive) return;
        setState(next);
        setError('');
        if (next.busy || next.permissions.length) delay = 1200;
      } catch (problem) { if (alive) fail(problem); }
      if (alive) { clearTimeout(timer); timer = setTimeout(poll, delay); }
    };
    refresh.current = () => void poll();
    void poll();
    return () => { alive = false; clearTimeout(timer); };
  }, [key, session, server, fail]);

  const run = useCallback(async (task: () => Promise<void>) => {
    if (working) return;
    setWorking(true);
    try { await task(); setError(''); } catch (problem) { fail(problem); } finally { setWorking(false); }
  }, [working, fail]);

  const saveKey = () => run(async () => {
    const code = draftKey.trim().toUpperCase();
    await loadHome(code);
    await SecureStore.setItemAsync(KEY, code);
    setKey(code);
    setDraftKey('');
  });

  const createProject = () => run(async () => {
    const name = newProject.trim();
    const result = await api<{ projects: string[] }>(server, key!, 'projects', { create: name });
    setProjects(result.projects);
    setProject(name);
    setNewProject('');
  });

  const start = () => run(async () => {
    const created = await api<{ id: string }>(server, key!, 'new', { project });
    setState(null);
    setSession({ id: created.id, title: 'New session', project });
  });

  const send = () => run(async () => {
    const text = input.trim();
    await api(server, key!, 'send', { session: session!.id, text });
    setInput('');
    refresh.current();
  });

  const answer = (permission: Permission, allow: boolean, folder = false) => run(async () => {
    await api(server, key!, 'permission', { session: session!.id, id: permission.id, allow, folder });
    setState((current) => current && { ...current, permissions: current.permissions.filter((item) => item.id !== permission.id) });
    refresh.current();
  });

  const busy = Boolean(state?.busy);
  const mode = state?.mode || 'manuale';
  const setMode = (next: Mode) => {
    const apply = () => run(async () => {
      await api(server, key!, 'mode', { session: session!.id, mode: next });
      setState((current) => current && { ...current, mode: next });
      refresh.current();
    });
    if (next !== 'libera') { void apply(); return; }
    Alert.alert('Without confirmations?', 'Qwen will be able to delete files, install programs and act on sites without asking you, even if a web page tricks it. Applies to this session and new ones, until you change it.', [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Turn on', style: 'destructive', onPress: () => void apply() },
    ]);
  };
  // When it is your turn (CAPTCHA, code) the PC's browser opens by itself.
  const handoff = state?.permissions.find((permission) => permission.action === 'web_ask_user');
  useEffect(() => { if (handoff?.id) setBrowser(true); }, [handoff?.id]);
  const back = () => { if (browser) { setBrowser(false); return; } if (dictation !== 'off') { void endDictation(false); return; } if (session) { setSession(null); setState(null); setInput(''); } else onClose(); };

  return (
    <Modal visible animationType="slide" onRequestClose={back}>
      <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <View style={[styles.header, { paddingTop: insets.top + 6 }]}>
          <Pressable onPress={back} hitSlop={10} style={styles.headerIcon} accessibilityLabel="Back"><Feather name={session ? 'chevron-left' : 'x'} size={22} color={C.text} /></Pressable>
          <View style={styles.titles}>
            <Text numberOfLines={1} style={styles.title}>{session ? session.title : 'Coding'}</Text>
            <Text numberOfLines={1} style={styles.caption}>{session ? `${session.project} · ${busy ? 'working…' : 'waiting'}` : 'Qwen with OpenCode on your PC'}</Text>
          </View>
          {busy ? <ActivityIndicator color={C.accent} style={styles.headerIcon} /> : null}
          {key ? <Pressable onPress={() => setBrowser(true)} hitSlop={8} style={styles.headerIcon} accessibilityLabel={handoff ? 'The browser is waiting for you' : state?.browser ? "Open the PC's browser" : 'Browser off'}>
            <Feather name="globe" size={20} color={handoff ? C.accent : C.dim} style={handoff ? null : { opacity: 0.45 }} />
            {handoff ? <View style={{ position: 'absolute', top: 2, right: 2, width: 9, height: 9, borderRadius: 5, backgroundColor: C.fail }} /> : null}
          </Pressable> : <View style={styles.headerIcon} />}
        </View>

        {error ? <Text style={styles.error}>{error}</Text> : null}

        {key === null ? <ActivityIndicator color={C.accent} style={styles.loading} /> : !key ? (
          <View style={styles.body}>
            <Text style={styles.heading}>Codice Coding</Text>
            <Text style={styles.note}>From here Qwen can write files and, with your permission, run commands on the PC. Enter the code saved in the PC's coding-state\app.pass file.</Text>
            <TextInput value={draftKey} onChangeText={setDraftKey} autoCapitalize="characters" autoCorrect={false} secureTextEntry placeholder="Codice" placeholderTextColor={C.dim} style={styles.field} onSubmitEditing={() => void saveKey()} />
            <Pressable onPress={() => void saveKey()} disabled={!draftKey.trim()} style={[styles.primary, !draftKey.trim() && styles.disabled]}><Text style={styles.primaryText}>{working ? 'Controllo…' : 'Entra'}</Text></Pressable>
          </View>
        ) : !session ? (
          <ScrollView contentContainerStyle={[styles.body, { paddingBottom: insets.bottom + 20 }]} keyboardShouldPersistTaps="handled">
            <Text style={styles.heading}>Folder</Text>
            <View style={styles.chips}>
              {projects.map((name) => <Pressable key={name} onPress={() => setProject(name)} style={[styles.chip, name === project && styles.chipActive]}><Text style={[styles.chipText, name === project && styles.chipTextActive]}>{name}</Text></Pressable>)}
            </View>
            <View style={styles.row}>
              <TextInput value={newProject} onChangeText={setNewProject} placeholder="New project" placeholderTextColor={C.dim} autoCorrect={false} style={[styles.field, styles.flex]} />
              <Pressable onPress={() => void createProject()} disabled={!newProject.trim()} style={[styles.square, !newProject.trim() && styles.disabled]} accessibilityLabel="Create project"><Feather name="folder-plus" size={18} color={C.text} /></Pressable>
            </View>
            <Pressable onPress={() => void start()} disabled={!project} style={[styles.primary, !project && styles.disabled]}><Text style={styles.primaryText}>{project ? `New session in ${project}` : 'Create a project first'}</Text></Pressable>
            <Logins call={call} />
            {sessions.length ? <Text style={styles.heading}>Sessions</Text> : null}
            {sessions.map((item) => (
              <Pressable key={item.id} onPress={() => { setState(null); setSession(item); }} style={styles.sessionRow}>
                <Text numberOfLines={1} style={styles.sessionTitle}>{item.title}</Text>
                <Text style={styles.caption}>{item.project}</Text>
              </Pressable>
            ))}
          </ScrollView>
        ) : (
          <>
            <View style={styles.modes}>
              <View style={styles.modeRow}>
                {MODES.map((item) => <Pressable key={item.id} onPress={() => setMode(item.id)} style={[styles.mode, mode === item.id && (item.id === 'libera' ? styles.modeDanger : styles.modeActive)]}><Text style={[styles.modeText, mode === item.id && styles.modeTextActive]}>{item.label}</Text></Pressable>)}
              </View>
              <Text style={[styles.caption, mode === 'libera' && { color: C.fail }]}>{MODES.find((item) => item.id === mode)?.note}</Text>
            </View>
            <ScrollView ref={scrollRef} style={styles.flex} contentContainerStyle={styles.timeline} keyboardShouldPersistTaps="handled" onContentSizeChange={() => scrollRef.current?.scrollToEnd({ animated: true })}>
              {!state ? <ActivityIndicator color={C.accent} /> : !state.items.length ? <Text style={styles.note}>Describe what you want to build in {session.project}. The model reads and edits the files on its own and asks before running commands.</Text> : null}
              {state?.items.map((item) => <TimelineItem key={item.id} item={item} markdown={markdown} loadImage={(name) => api<{ uri: string }>(server, key, 'image', { name }).then((result) => result.uri)} />)}
              {state?.permissions.map((permission) => (
                <View key={permission.id} style={styles.approval}>
                  <Text style={styles.approvalTitle}>{ACTIONS[permission.action] || `Allow: ${permission.action}?`}</Text>
                  <Text selectable style={styles.code}>{permission.resources.join('\n')}</Text>
                  {permission.action === 'web_ask_user' ? <Pressable onPress={() => setBrowser(true)} style={styles.secondary}><Text style={styles.secondaryText}>Open the browser</Text></Pressable> : null}
                  {permission.folder ? <Pressable onPress={() => void answer(permission, true, true)} style={styles.secondary}><Text style={styles.secondaryText}>Authorize the whole folder for this session</Text><Text style={styles.caption}>{permission.folder}</Text></Pressable> : null}
                  <View style={styles.row}>
                    <Pressable onPress={() => void answer(permission, false)} style={[styles.secondary, styles.flex]}><Text style={styles.secondaryText}>{permission.action === 'web_ask_user' ? 'Cancel' : permission.action === 'web_login_save' ? 'Don’t save' : 'No'}</Text></Pressable>
                    <Pressable onPress={() => void answer(permission, true)} style={[styles.primary, styles.flex, styles.noMargin]}><Text style={styles.primaryText}>{permission.action === 'web_ask_user' ? 'Done' : permission.action === 'web_login_save' ? 'Save' : 'Allow once'}</Text></Pressable>
                  </View>
                </View>
              ))}
              <AdminApproval call={call} />
              {busy && !state?.permissions.length ? <Activity live={state?.live} /> : null}
            </ScrollView>
            <View style={[styles.composer, { marginBottom: Math.max(insets.bottom, 10) }]}>
              <TextInput value={input} onChangeText={setInput} editable={dictation === 'off'} placeholder={dictation === 'recording' ? 'Listening…' : dictation === 'transcribing' ? 'Transcribing…' : 'What should I do?'} placeholderTextColor={C.dim} multiline autoCorrect={false} maxLength={20000} style={styles.input} />
              {dictation === 'recording' ? <>
                <View accessibilityLabel="Microphone volume" style={styles.meter}><View style={[styles.meterFill, { height: `${Math.max(6, Math.round(Math.sqrt(micLevel) * 100))}%` }]} /></View>
                <Pressable onPress={() => void endDictation(false)} style={styles.mic} accessibilityLabel="Cancel dictation"><Feather name="x" size={19} color={C.muted} /></Pressable>
                <Pressable onPress={() => void endDictation(true)} style={styles.send} accessibilityLabel="Confirm dictation"><Feather name="check" size={19} color="#171a10" /></Pressable>
              </> : <>
                {dictation === 'transcribing' ? <ActivityIndicator color={C.accent} style={styles.mic} /> : <Pressable onPress={() => void startDictation()} style={styles.mic} accessibilityLabel="Dictate the message"><Feather name="mic" size={19} color={C.muted} /></Pressable>}
                {busy && !input.trim()
                  ? <Pressable onPress={() => void run(async () => { await api(server, key, 'stop', { session: session.id }); refresh.current(); })} style={styles.send} accessibilityLabel="Stop"><Feather name="square" size={15} color="#171a10" /></Pressable>
                  : <Pressable onPress={() => void send()} disabled={!input.trim() || dictation !== 'off'} style={[styles.send, !input.trim() && styles.disabled]} accessibilityLabel="Send"><Feather name="arrow-up" size={19} color="#171a10" /></Pressable>}
              </>}
            </View>
          </>
        )}
      </KeyboardAvoidingView>
      {browser ? <BrowserView call={call} onClose={() => setBrowser(false)} request={handoff?.resources.join('\n')} onAnswer={(done) => { if (handoff) { void answer(handoff, done); setBrowser(false); } }} /> : null}
    </Modal>
  );
}

function TimelineItem({ item, markdown, loadImage }: { item: Item; markdown: object; loadImage: (name: string) => Promise<string> }) {
  const [open, setOpen] = useState(false);
  const [image, setImage] = useState('');
  useEffect(() => {
    if (!item.image) return;
    let alive = true;
    loadImage(item.image).then((uri) => { if (alive) setImage(uri); }).catch(() => undefined);
    return () => { alive = false; };
  }, [item.image]);
  if (item.kind === 'user') return <View style={styles.userBubble}><Text selectable style={styles.userText}>{item.text}</Text></View>;
  if (item.kind === 'text') return <Markdown style={markdown}>{item.text || ''}</Markdown>;
  if (item.kind === 'reasoning') return <Reasoning text={item.text || ''} />;
  if (item.kind === 'error') return <Text style={styles.error}>{item.text === 'Step interrupted' ? 'Stopped' : item.text}</Text>;
  const icon = item.status === 'error' ? 'x-circle' : item.status === 'completed' ? 'check' : 'loader';
  return (
    <Pressable onPress={() => setOpen(!open)} style={styles.tool}>
      <View style={styles.toolLine}>
        <Feather name={icon} size={13} color={item.status === 'error' ? C.fail : C.accent} />
        <Text style={styles.toolName}>{item.name}</Text>
        <Text numberOfLines={open ? undefined : 1} ellipsizeMode="middle" style={styles.toolLabel}>{item.label}</Text>
      </View>
      {image ? <Image source={{ uri: image }} style={[styles.shot, open && styles.shotOpen]} resizeMode="contain" /> : null}
      {open && item.output ? <Text selectable style={styles.code}>{item.output}</Text> : null}
    </Pressable>
  );
}

const clock = (seconds: number) => seconds < 60 ? `${seconds}s` : `${Math.floor(seconds / 60)}m ${seconds % 60}s`;

/** Live: phase, tool, what it is writing or running and for how long. */
function Activity({ live }: { live?: Live | null }) {
  const [tick, setTick] = useState(0);
  useEffect(() => {
    setTick(0);
    const timer = setInterval(() => setTick((value) => value + 1), 1000);
    return () => clearInterval(timer);
  }, [live]);
  return (
    <View style={styles.live}>
      <View style={styles.thinking}>
        <ActivityIndicator size="small" color={C.accent} />
        <Text style={[styles.toolName, styles.flex]}>{live?.title || 'Connecting…'}</Text>
        {live ? <Text style={styles.note}>{clock(live.seconds + tick)} · total {clock(live.total + tick)}</Text> : null}
      </View>
      {live?.note ? <Text style={styles.note}>{live.note}</Text> : null}
      {live?.detail ? <View style={styles.liveBox}><Text style={styles.liveText} numberOfLines={12} ellipsizeMode="head">{live.detail}</Text></View> : null}
    </View>
  );
}

function Reasoning({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  return (
    <Pressable onPress={() => setOpen(!open)} style={styles.tool}>
      <Text style={styles.note} numberOfLines={open ? undefined : 2}>{open ? '▾' : '▸'} Reasoning: {text}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: C.bg },
  header: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 14, paddingBottom: 8, backgroundColor: C.header, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: C.line },
  headerIcon: { width: 34, height: 38, alignItems: 'center', justifyContent: 'center' },
  titles: { flex: 1, gap: 3 },
  title: { color: C.text, fontSize: 15, fontWeight: '600' },
  caption: { color: C.muted, fontSize: 11 },
  error: { color: C.fail, fontSize: 12, paddingHorizontal: 17, paddingVertical: 6 },
  loading: { marginTop: 40 },
  body: { padding: 17, gap: 12 },
  heading: { color: C.text, fontSize: 17, fontWeight: '700', marginTop: 6 },
  note: { color: C.muted, fontSize: 13, lineHeight: 19 },
  field: { minHeight: 46, borderRadius: 12, borderWidth: 1, borderColor: '#3a3d45', backgroundColor: C.panel, color: C.text, paddingHorizontal: 12, fontSize: 14 },
  row: { flexDirection: 'row', gap: 9, alignItems: 'center' },
  flex: { flex: 1 },
  square: { width: 46, height: 46, borderRadius: 12, backgroundColor: C.panel2, alignItems: 'center', justifyContent: 'center' },
  primary: { minHeight: 46, borderRadius: 12, backgroundColor: C.accent, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 14, marginTop: 4 },
  primaryText: { color: '#171a10', fontSize: 13, fontWeight: '700' },
  noMargin: { marginTop: 0 },
  secondary: { minHeight: 46, borderRadius: 12, borderWidth: 1, borderColor: '#3a3d45', alignItems: 'center', justifyContent: 'center' },
  secondaryText: { color: C.text, fontSize: 13, fontWeight: '600' },
  disabled: { opacity: 0.4 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: { paddingHorizontal: 12, paddingVertical: 9, borderRadius: 11, borderWidth: 1, borderColor: C.line },
  chipActive: { borderColor: C.accent, backgroundColor: C.user },
  chipText: { color: C.muted, fontSize: 13 },
  chipTextActive: { color: C.text, fontWeight: '600' },
  sessionRow: { paddingVertical: 11, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: C.line, gap: 3 },
  sessionTitle: { color: C.text, fontSize: 14 },
  timeline: { padding: 17, gap: 12 },
  userBubble: { alignSelf: 'flex-end', maxWidth: '87%', backgroundColor: C.panel, borderWidth: 1, borderColor: C.line, borderRadius: 4, paddingHorizontal: 13, paddingVertical: 9 },
  userText: { color: C.text, fontSize: 15, lineHeight: 22 },
  modes: { paddingHorizontal: 13, paddingTop: 9, gap: 5 },
  modeRow: { flexDirection: 'row', gap: 6 },
  mode: { flex: 1, height: 34, borderRadius: 10, borderWidth: 1, borderColor: C.line, alignItems: 'center', justifyContent: 'center' },
  modeActive: { borderColor: C.accent, backgroundColor: C.user },
  modeDanger: { borderColor: C.fail, backgroundColor: '#2a1b1c' },
  modeText: { color: C.muted, fontSize: 12 },
  modeTextActive: { color: C.text, fontWeight: '600' },
  tool: { gap: 6 },
  live: { gap: 7, borderWidth: 1, borderColor: C.line, borderRadius: 12, padding: 11 },
  liveBox: { backgroundColor: C.panel, borderRadius: 8, padding: 9 },
  liveText: { color: C.muted, fontSize: 11, lineHeight: 16, fontFamily: 'Menlo' },
  shot: { width: '100%', height: 200, borderRadius: 10, backgroundColor: '#0b0c0e' },
  shotOpen: { height: 420 },
  toolLine: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  toolName: { color: C.text, fontSize: 12, fontWeight: '600' },
  toolLabel: { flex: 1, color: C.muted, fontSize: 12 },
  code: { color: '#e5e9d8', backgroundColor: '#0b0c0e', borderRadius: 10, padding: 10, fontSize: 12, fontFamily: Platform.OS === 'ios' ? 'Menlo' : 'monospace' },
  approval: { gap: 10, padding: 13, borderRadius: 14, borderWidth: 1, borderColor: C.accent, backgroundColor: C.panel },
  approvalTitle: { color: C.text, fontSize: 14, fontWeight: '700' },
  thinking: { flexDirection: 'row', alignItems: 'center', gap: 9 },
  composer: { flexDirection: 'row', alignItems: 'flex-end', gap: 8, marginHorizontal: 13, marginTop: 7, padding: 7, paddingLeft: 13, borderRadius: 18, borderWidth: 1, borderColor: '#383b43', backgroundColor: C.panel },
  input: { flex: 1, maxHeight: 128, minHeight: 37, paddingTop: 8, color: C.text, fontSize: 15 },
  mic: { width: 36, height: 38, alignItems: 'center', justifyContent: 'center' },
  meter: { width: 5, height: 28, borderRadius: 3, backgroundColor: C.line, justifyContent: 'flex-end', overflow: 'hidden', alignSelf: 'center' },
  meterFill: { width: 5, backgroundColor: C.accent },
  send: { width: 38, height: 38, borderRadius: 12, backgroundColor: C.accent, alignItems: 'center', justifyContent: 'center' },
});
