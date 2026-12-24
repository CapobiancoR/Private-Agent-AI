import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  AppState,
  Keyboard,
  KeyboardAvoidingView,
  Linking,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StatusBar,
  StyleSheet,
  Text,
  TextInput,
  View,
  type ScrollViewInstance,
} from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import * as SecureStore from 'expo-secure-store';
import { SafeAreaProvider, SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';
import { Feather } from '@expo/vector-icons';
import Markdown from 'react-native-markdown-display';
import { AnswerError, cancelChat, ChatMessage, checkServer, followChat, normalizeBaseUrl, StreamEvent } from './src/chat';
import { clearPending, loadPending, registerDevice, savePending, watchTurn } from './src/turns';
import { Activity, liveLabel } from './src/Activity';
import { C } from './src/theme';
import { VoiceMode } from './src/VoiceMode';
import { Sidebar } from './src/Sidebar';
import { CodingScreen } from './src/CodingScreen';
import type { CodingSession } from './src/Sidebar';
import { MemoryScreen } from './src/MemoryScreen';
import { DocsScreen } from './src/DocsScreen';
import { LoginsScreen } from './src/LoginsScreen';
import type { Bot } from './src/rag';
import { ModelScreen } from './src/ModelScreen';
import { AccessScreen } from './src/AccessScreen';
import { memory } from './src/memory';
import { Conversation, deleteMessages, loadIndex, loadMessages, provisionalTitle, requestTitle, saveIndex, saveMessages } from './src/conversations';
import { useDictation } from './src/dictation';

// Plain HTTP is fine here: Tailscale already encrypts the link, and app.json allows it only for *.ts.net.
// In the desktop app the interface is served by the server itself.
const DEFAULT_SERVER = Platform.OS === 'web' ? window.location.origin : (process.env.EXPO_PUBLIC_DEFAULT_SERVER ?? '');
const SERVER_KEY = 'qwen_server_url';
type Message = { id: string; role: 'user' | 'assistant'; content: string; trace?: StreamEvent[]; live?: string; pending?: boolean; error?: string; canceled?: boolean };

const STAGES: Record<string, string> = { decision: 'Sto pensando…', selection: 'Choosing sources', reading: 'Reading sources', answer: 'Scrivo la risposta…' };

function makeId() { return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`; }

/** What is worth keeping and sending to the model: no placeholders, errors or interrupted answers. */
function toHistory(messages: Message[]): ChatMessage[] {
  return messages.filter((message) => message.content.trim() && (message.role === 'user' || (!message.pending && !message.error && !message.canceled)))
    .map(({ role, content }) => ({ role, content }));
}
function AppContent() {
  const insets = useSafeAreaInsets();
  const [server, setServer] = useState(DEFAULT_SERVER);
  const [serverDraft, setServerDraft] = useState(DEFAULT_SERVER);
  // Every opened conversation stays in memory, so an answer keeps streaming while another one is on screen.
  const [threads, setThreads] = useState<Record<string, Message[]>>({});
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState(makeId);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [menuVisible, setMenuVisible] = useState(false);
  const messages = useMemo(() => threads[activeId] || [], [threads, activeId]);
  const threadsRef = useRef(threads);
  threadsRef.current = threads;
  const indexRef = useRef<Conversation[]>([]);
  const deletedRef = useRef(new Set<string>());
  const [input, setInput] = useState('');
  const [phase, setPhase] = useState('Local connection');
  const [connected, setConnected] = useState<boolean | null>(null);
  const [checking, setChecking] = useState(false);
  const [settingsVisible, setSettingsVisible] = useState(false);
  const [codingVisible, setCodingVisible] = useState(false);
  const [codingSession, setCodingSession] = useState<CodingSession | null>(null);
  const [unread, setUnread] = useState<string[]>([]);
  const [memoryVisible, setMemoryVisible] = useState(false);
  const [docsVisible, setDocsVisible] = useState(false);
  const [loginsVisible, setLoginsVisible] = useState(false);
  // Conversations started from a knowledge-base bot: the bot stays tied to the conversation.
  const botsRef = useRef<Record<string, { id: string; name: string }>>({});
  const [modelVisible, setModelVisible] = useState(false);
  const [accessVisible, setAccessVisible] = useState(false);
  const { dictation, micLevel, startDictation, endDictation } = useDictation(server, input, setInput);
  const [voiceHistory, setVoiceHistory] = useState<ChatMessage[] | null>(null);
  const scrollRef = useRef<ScrollViewInstance | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const turnRef = useRef<{ server: string; turn: string } | null>(null);
  const runningRef = useRef(false);
  const serverRef = useRef(server);
  serverRef.current = server;

  const sending = busyId === activeId;
  const botOf = useCallback((id: string) => botsRef.current[id] || indexRef.current.find((item) => item.id === id)?.bot, []);

  const open = useCallback(async (id: string) => {
    if (!threadsRef.current[id]) {
      const saved = await loadMessages(id).catch(() => []);
      setThreads((current) => current[id] ? current : { ...current, [id]: saved.map((message) => ({ id: makeId(), role: message.role, content: message.content })) });
    }
    setActiveId(id);
  }, []);

  const updateIndex = useCallback((change: (list: Conversation[]) => Conversation[]) => {
    indexRef.current = change(indexRef.current).sort((a, b) => b.updatedAt - a.updatedAt);
    setConversations(indexRef.current);
    void saveIndex(indexRef.current).catch(() => undefined);
  }, []);

  useEffect(() => {
    let active = true;
    SecureStore.getItemAsync(SERVER_KEY)
      .then((saved) => { if (active && saved) { setServer(saved); setServerDraft(saved); } })
      .catch(() => undefined);
    loadIndex()
      .then(async (list) => {
        if (!active) return;
        indexRef.current = list;
        setConversations(list);
        if (list.length) await open(list[0].id);
      })
      .catch(() => undefined);
    return () => { active = false; abortRef.current?.abort(); };
  }, [open]);

  const persist = useCallback(async (id: string, next: Message[]) => {
    const history = toHistory(next).slice(-200);
    if (!history.length || deletedRef.current.has(id)) return;
    await saveMessages(id, history).catch(() => undefined);
    updateIndex((list) => {
      const existing = list.find((item) => item.id === id);
      const bot = botsRef.current[id];
      const entry = existing ? { ...existing, updatedAt: Date.now() } : { id, title: provisionalTitle(history[0].content), updatedAt: Date.now(), titledAt: 0, ...(bot ? { bot } : {}) };
      return [entry, ...list.filter((item) => item.id !== id)];
    });
  }, [updateIndex]);

  // The model writes the title after the first answer, and again on leaving a conversation that grew.
  const retitle = useCallback(async (id: string, next?: Message[]) => {
    const history = toHistory(next || threadsRef.current[id] || []);
    const entry = indexRef.current.find((item) => item.id === id);
    if (!entry || history.length < 2 || history.length <= entry.titledAt) return;
    try {
      const title = await requestTitle(server, history);
      if (title) updateIndex((list) => list.map((item) => item.id === id ? { ...item, title, titledAt: history.length } : item));
    } catch { /* the provisional title stays */ }
  }, [server, updateIndex]);

  const ping = useCallback(async (url = server) => {
    setChecking(true);
    try {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 6500);
      const result = await checkServer(url, controller.signal);
      clearTimeout(timeout);
      setConnected(result.status !== 'model_not_ready');
      setPhase(result.status === 'model_not_ready' ? 'Model starting' : 'Connected');
    } catch {
      setConnected(false);
      setPhase('Unreachable');
    } finally { setChecking(false); }
  }, [server]);

  useEffect(() => { void ping(); }, [ping]);
  useEffect(() => { if (connected === true) void registerDevice(server).catch(() => undefined); }, [connected, server]);

  // Dot on answers that arrived while you were looking elsewhere; it disappears when you open that chat.
  useEffect(() => { AsyncStorage.getItem('qwen_unread').then((saved) => { if (saved) setUnread(JSON.parse(saved)); }).catch(() => undefined); }, []);
  useEffect(() => {
    if (!codingVisible && unread.includes(activeId)) { setUnread((current) => current.filter((id) => id !== activeId)); return; }
    void AsyncStorage.setItem('qwen_unread', JSON.stringify(unread));
  }, [unread, activeId, codingVisible]);

  // Once only: conversations already on the phone enter the shared memory.
  useEffect(() => {
    if (connected !== true) return;
    void (async () => {
      if (await AsyncStorage.getItem('qwen_memory_imported')) return;
      const list = await loadIndex();
      const all = await Promise.all(list.slice(0, 100).map(async (item) => ({ id: item.id, messages: await loadMessages(item.id).catch(() => []) })));
      await memory(server, { action: 'import', conversations: all });
      await AsyncStorage.setItem('qwen_memory_imported', '1');
    })().catch(() => undefined);
  }, [connected, server]);

  const saveServer = useCallback(async () => {
    const normalized = normalizeBaseUrl(serverDraft);
    if (!/^(https:\/\/|http:\/\/[a-z0-9.-]+\.ts\.net(:\d+)?$)/i.test(normalized)) {
      Alert.alert('Invalid address', 'Use the PC’s Tailscale address, for example http://desktop-….ts.net:8090.');
      return;
    }
    setServer(normalized);
    await SecureStore.setItemAsync(SERVER_KEY, normalized).catch(() => undefined);
    setSettingsVisible(false);
    void ping(normalized);
  }, [serverDraft, ping]);

  const setMessage = useCallback((conversation: string, id: string, update: (message: Message) => Message) => {
    setThreads((current) => ({ ...current, [conversation]: (current[conversation] || []).map((message) => message.id === id ? update(message) : message) }));
  }, []);

  /** Generates or resumes the answer to `base`, which ends with the user's message. */
  const answer = useCallback(async (address: string, conversation: string, base: Message[], turn: string, resume: boolean) => {
    runningRef.current = true;
    setBusyId(conversation);
    setPhase(resume ? 'Resuming the answer…' : 'Qwen is thinking…');
    const assistantId = makeId();
    const placeholder: Message = { id: assistantId, role: 'assistant', content: '', pending: true, trace: [] };
    setThreads((current) => ({ ...current, [conversation]: [...base, placeholder] }));
    const controller = new AbortController();
    abortRef.current = controller;
    turnRef.current = { server: address, turn };
    const watch = watchTurn();
    let outcome = 'The answer is ready.';
    let answerText = '';
    let paintTimer: ReturnType<typeof setTimeout> | null = null;
    const paint = () => { paintTimer = null; setMessage(conversation, assistantId, (message) => ({ ...message, content: answerText })); };
    const trace: StreamEvent[] = [];
    try {
      await followChat(address, { messages: toHistory(base), conversation, turn, bot: botOf(conversation)?.id }, (event) => {
        if (event.type === 'token') {
          answerText += String(event.text || '');
          paintTimer ??= setTimeout(paint, 60);
          setPhase('Generating…');
        } else if (event.type === 'activity') {
          trace.push(event);
          const live = liveLabel(event);
          setMessage(conversation, assistantId, (message) => ({ ...message, trace: [...trace], ...(live ? { live } : {}) }));
          if (live) setPhase('Searching the web…');
        } else if (event.type === 'status') {
          const live = STAGES[String((event as any).stage)] || 'Working…';
          setMessage(conversation, assistantId, (message) => ({ ...message, live }));
        } else if (event.type === 'sources') {
          trace.push(event);
          setMessage(conversation, assistantId, (message) => ({ ...message, trace: [...trace] }));
        }
      }, controller.signal, { resume, attempt: watch.attempt, pause: watch.pause });
      if (!answerText.trim()) throw new AnswerError('The model finished without sending any text. Try again.');
      const done = [...base, { ...placeholder, content: answerText, trace, pending: false }];
      setThreads((current) => ({ ...current, [conversation]: done }));
      await persist(conversation, done);
      await clearPending().catch(() => undefined);
      void retitle(conversation, done);
      setConnected(true);
      setPhase(`Done · ${answerText.length} characters`);
    } catch (error) {
      outcome = 'The answer was interrupted.';
      if (controller.signal.aborted) {
        setMessage(conversation, assistantId, (message) => ({ ...message, pending: false, canceled: true }));
        setPhase('Answer stopped');
        await clearPending().catch(() => undefined);
      } else {
        const message = error instanceof Error ? error.message : 'Error while answering.';
        setMessage(conversation, assistantId, (current) => ({ ...current, pending: false, error: message }));
        setConnected(false);
        setPhase('Connection error');
        // If the PC was merely unreachable the answer stays pending and is resumed on return.
        if (error instanceof AnswerError) await clearPending().catch(() => undefined);
      }
    } finally {
      if (paintTimer) { clearTimeout(paintTimer); paint(); }
      abortRef.current = null;
      turnRef.current = null;
      runningRef.current = false;
      setBusyId(null);
      setUnread((current) => current.includes(conversation) ? current : [...current, conversation]);
      if (!controller.signal.aborted) void watch.finish(outcome);
      else void watch.finish('Answer stopped.');
    }
  }, [persist, retitle, setMessage, botOf]);

  const send = useCallback(async (text = input) => {
    const prompt = text.trim();
    if (!prompt || sending) return;
    if (busyId || runningRef.current) { Alert.alert('Un momento', 'Qwen is still answering in another conversation.'); return; }
    const conversation = activeId;
    Keyboard.dismiss();
    setInput('');
    runningRef.current = true;
    const base: Message[] = [...messages, { id: makeId(), role: 'user', content: prompt }];
    setThreads((current) => ({ ...current, [conversation]: base }));
    const turn = `t-${makeId()}-${Math.random().toString(36).slice(2, 8)}`;
    await persist(conversation, base);
    await savePending({ conversation, turn }).catch(() => undefined);
    await answer(server, conversation, base, turn, false);
  }, [input, messages, activeId, busyId, persist, sending, server, answer]);

  // On launch and on return to the foreground: if an answer is pending it is resumed.
  const resumePending = useCallback(async () => {
    if (runningRef.current) return;
    runningRef.current = true;
    try {
      const pending = await loadPending();
      if (!pending) return;
      const history = await loadMessages(pending.conversation).catch(() => []);
      if (history[history.length - 1]?.role !== 'user') { await clearPending(); return; }
      const address = (await SecureStore.getItemAsync(SERVER_KEY).catch(() => null)) || serverRef.current;
      setActiveId(pending.conversation);
      await answer(address, pending.conversation, history.map((message) => ({ id: makeId(), role: message.role, content: message.content })), pending.turn, true);
    } finally { runningRef.current = false; }
  }, [answer]);

  useEffect(() => {
    void loadIndex().then((list) => { indexRef.current = list; return resumePending(); }).catch(() => undefined);
    const subscription = AppState.addEventListener('change', (state) => { if (state === 'active') void resumePending().catch(() => undefined); });
    return () => subscription.remove();
  }, [resumePending]);

  const stop = useCallback(() => {
    const running = turnRef.current;
    if (running) void cancelChat(running.server, running.turn).catch(() => undefined);
    abortRef.current?.abort();
  }, []);
  const show = useCallback((id: string | null) => {
    setMenuVisible(false);
    if (id === activeId) return;
    void retitle(activeId);
    setInput('');
    setPhase('Connected');
    if (id) void open(id);
    else setActiveId(makeId());
  }, [activeId, open, retitle]);

  const askBot = useCallback((bot: Bot) => {
    setDocsVisible(false);
    void retitle(activeId);
    const id = makeId();
    botsRef.current[id] = { id: bot.id, name: bot.name };
    setInput('');
    setPhase('Connected');
    setActiveId(id);
  }, [activeId, retitle]);

  const openMenu = useCallback(() => { Keyboard.dismiss(); setMenuVisible(true); }, []);

  const remove = useCallback((id: string) => {
    deletedRef.current.add(id);
    if (id === busyId) stop();
    updateIndex((list) => list.filter((item) => item.id !== id));
    void deleteMessages(id).catch(() => undefined);
    void memory(server, { action: 'forget', conversation: id }).catch(() => undefined);
    if (id === activeId) { setActiveId(makeId()); setInput(''); setPhase('Connected'); }
  }, [activeId, busyId, server, updateIndex, stop]);

  const openVoice = useCallback(() => {
    if (busyId) { Alert.alert('Un momento', 'Qwen is still answering in another conversation.'); return; }
    Keyboard.dismiss();
    setVoiceHistory(toHistory(messages));
  }, [busyId, messages]);

  const addVoiceTurn = useCallback((user: string, assistant: string) => {
    const next: Message[] = [...(threadsRef.current[activeId] || []), { id: makeId(), role: 'user', content: user }, { id: makeId(), role: 'assistant', content: assistant }];
    threadsRef.current = { ...threadsRef.current, [activeId]: next };
    setThreads(threadsRef.current);
    void persist(activeId, next);
  }, [activeId, persist]);

  const closeVoice = useCallback(() => {
    setVoiceHistory(null);
    void retitle(activeId);
  }, [activeId, retitle]);

  const statusColor = connected === true ? C.accent : connected === false ? C.fail : C.muted;
  const onLinkPress = useCallback((_event: unknown, url: string) => { void Linking.openURL(url).catch(() => undefined); return false; }, []);
  const suggestions = useMemo(() => ['Explain machine learning in a simple way', 'What are today’s most important news?', 'Help me write a Python function'], []);

  return (
    <SafeAreaView style={styles.safe} edges={['top', 'left', 'right']}>
      <StatusBar barStyle="light-content" />
      <View style={styles.header}>
        <Pressable onPress={openMenu} disabled={dictation !== 'off'} hitSlop={10} style={styles.headerIcon} accessibilityLabel="Open conversations"><Feather name="menu" size={21} color={C.text} /></Pressable>
        <View style={styles.headerTitles}><Text numberOfLines={1} style={styles.brand}>{conversations.find((item) => item.id === activeId)?.title || botOf(activeId)?.name || 'Private Agent'}</Text><View style={styles.statusLine}><View style={[styles.dot, { backgroundColor: statusColor }]} /><Text numberOfLines={1} style={styles.statusText}>{phase}</Text></View></View>
        <Pressable onPress={() => show(null)} disabled={dictation !== 'off'} hitSlop={10} style={styles.headerIcon} accessibilityLabel="New chat"><Feather name="edit" size={19} color={C.muted} /></Pressable>
      </View>

      <KeyboardAvoidingView style={styles.content} behavior={Platform.OS === 'ios' ? 'padding' : undefined} keyboardVerticalOffset={0}>
        <ScrollView
          ref={scrollRef}
          style={styles.scroll}
          contentContainerStyle={[styles.messageList, messages.length === 0 && styles.emptyMessageList]}
          keyboardShouldPersistTaps="handled"
          onContentSizeChange={() => scrollRef.current?.scrollToEnd({ animated: true })}
        >
          {messages.length === 0 ? (
            <View style={styles.welcome}>
              <View style={styles.heroMark}><Text style={styles.heroLetter}>Q</Text></View>
              <Text style={styles.welcomeTitle}>{botOf(activeId) ? botOf(activeId)?.name : 'Ask anything.'}</Text>
              <Text style={styles.welcomeCopy}>{botOf(activeId) ? 'Bot specialized in the documents of this knowledge base: it answers only from them and cites the passages.' : 'Qwen runs on your own computer. Answers and web search come straight from your private instance.'}</Text>
              <View style={styles.suggestions}>
                {(botOf(activeId) ? [] : suggestions).map((suggestion, index) => <Pressable key={suggestion} onPress={() => void send(suggestion)} style={({ pressed }) => [styles.suggestion, pressed && styles.pressed]}><Text style={styles.suggestionText}>{suggestion}</Text><Feather name={index === 1 ? 'search' : 'arrow-up-right'} size={15} color={C.muted} /></Pressable>)}
              </View>
            </View>
          ) : messages.map((message) => <MessageCard key={message.id} message={message} onLinkPress={onLinkPress} />)}
          {connected === false && !sending && messages.length === 0 ? <Pressable onPress={() => void ping()} style={styles.connectionWarning}><Feather name="wifi-off" size={15} color={C.fail} /><Text style={styles.connectionWarningText}>Server unreachable · tap to retry</Text></Pressable> : null}
        </ScrollView>

        <View style={[styles.composerWrap, { paddingBottom: Math.max(insets.bottom, 10) }]}>
          <View style={styles.composer}>
            <TextInput
              value={input}
              onChangeText={setInput}
              editable={!sending && dictation === 'off'}
              placeholder={dictation === 'recording' ? 'Parla, ti ascolto…' : dictation === 'transcribing' ? 'Trascrivo…' : 'Write a message…'}
              placeholderTextColor={C.dim}
              multiline
              maxLength={12000}
              style={styles.input}
              accessibilityLabel="Message"
            />
            {dictation === 'recording' ? <View accessibilityLabel="Microphone volume" style={styles.meter}><View style={[styles.meterFill, { height: `${Math.max(6, Math.round(Math.sqrt(micLevel) * 100))}%` }]} /></View> : null}
            {dictation === 'recording' ? <>
              <Pressable accessibilityLabel="Cancel dictation" onPress={() => void endDictation(false)} style={styles.micButton}><Feather name="x" size={19} color={C.muted} /></Pressable>
              <Pressable accessibilityLabel="Confirm dictation" onPress={() => void endDictation(true)} style={styles.sendButton}><Feather name="check" size={19} color="#171a10" /></Pressable>
            </> : <>
              {dictation === 'transcribing' ? <ActivityIndicator color={C.accent} style={styles.micButton} /> : !sending ? <Pressable accessibilityLabel="Dictate the message" onPress={() => void startDictation()} style={styles.micButton}><Feather name="mic" size={19} color={C.muted} /></Pressable> : null}
              <Pressable
                accessibilityLabel={sending ? 'Stop answer' : input.trim() ? 'Send message' : 'Voice conversation'}
                onPress={sending ? stop : input.trim() ? () => void send() : openVoice}
                disabled={dictation !== 'off'}
                style={({ pressed }) => [styles.sendButton, pressed && styles.pressed]}
              >
                <Feather name={sending ? 'square' : input.trim() ? 'arrow-up' : 'headphones'} size={sending ? 15 : 19} color="#171a10" />
              </Pressable>
            </>}
          </View>
          <View style={styles.composerFoot}><Feather name="globe" size={12} color={C.dim} /><Text style={styles.composerHint}>Qwen searches the web when needed · up to 6 sources</Text><Text style={styles.modelTag}>35B</Text></View>
        </View>
      </KeyboardAvoidingView>

      <Sidebar
        visible={menuVisible}
        server={server}
        unread={unread}
        onCodingSession={(item) => { setMenuVisible(false); setCodingSession(item); setTimeout(() => setCodingVisible(true), 350); }}
        conversations={conversations}
        activeId={activeId}
        busyId={busyId}
        onSelect={show}
        onNew={() => show(null)}
        onDelete={remove}
        onCoding={() => { setMenuVisible(false); setCodingSession(null); setTimeout(() => setCodingVisible(true), 350); }}
        onMemory={() => { setMenuVisible(false); setTimeout(() => setMemoryVisible(true), 350); }}
        onDocs={() => { setMenuVisible(false); setTimeout(() => setDocsVisible(true), 350); }}
        onLogins={() => { setMenuVisible(false); setTimeout(() => setLoginsVisible(true), 350); }}
        onModel={() => { setMenuVisible(false); setTimeout(() => setModelVisible(true), 350); }}
        onAccess={() => { setMenuVisible(false); setTimeout(() => setAccessVisible(true), 350); }}
        onSettings={() => { setMenuVisible(false); setServerDraft(server); setTimeout(() => setSettingsVisible(true), 350); }}
        onClose={() => setMenuVisible(false)}
      />

      {codingVisible ? <CodingScreen server={server} initial={codingSession} markdown={markdownStyles} onClose={() => setCodingVisible(false)} /> : null}

      {memoryVisible ? <MemoryScreen server={server} onClose={() => setMemoryVisible(false)} /> : null}
      {docsVisible ? <DocsScreen server={server} onClose={() => setDocsVisible(false)} onAsk={askBot} /> : null}
      {loginsVisible ? <LoginsScreen server={server} onClose={() => setLoginsVisible(false)} /> : null}
      {modelVisible ? <ModelScreen server={server} onClose={() => setModelVisible(false)} /> : null}
      {accessVisible ? <AccessScreen server={server} onClose={() => setAccessVisible(false)} /> : null}

      {voiceHistory ? <VoiceMode conversation={activeId} server={server} history={voiceHistory} onTurn={addVoiceTurn} onClose={closeVoice} /> : null}

      <Modal visible={settingsVisible} transparent animationType="slide" onRequestClose={() => setSettingsVisible(false)}>
        <View style={styles.modalScrim}><Pressable style={StyleSheet.absoluteFill} onPress={() => setSettingsVisible(false)} /><View style={[styles.sheet, { paddingBottom: Math.max(insets.bottom, 22) }]}>
          <View style={styles.sheetHandle} /><View style={styles.sheetTop}><View><Text style={styles.sheetTitle}>Connection</Text><Text style={styles.sheetCaption}>Your private Qwen instance</Text></View><Pressable onPress={() => setSettingsVisible(false)} style={styles.closeButton}><Feather name="x" size={19} color={C.muted} /></Pressable></View>
          <Text style={styles.fieldLabel}>Computer’s Tailscale address</Text>
          <TextInput value={serverDraft} onChangeText={setServerDraft} placeholder="http://pc-name.tailnet.ts.net:8090" placeholderTextColor={C.dim} autoCapitalize="none" autoCorrect={false} keyboardType="url" selectTextOnFocus style={styles.serverInput} />
          <View style={styles.privateNote}><Feather name="shield" size={15} color={C.accent} /><Text style={styles.privateNoteText}>To connect away from home, Tailscale must be running on your iPhone and your computer. The server is not exposed to the public.</Text></View>
          <Pressable onPress={saveServer} style={({ pressed }) => [styles.saveButton, pressed && styles.pressed]}><Text style={styles.saveButtonText}>Save and verify</Text>{checking ? <ActivityIndicator size="small" color="#171a10" /> : <Feather name="arrow-right" size={16} color="#171a10" />}</Pressable>
          <Pressable onPress={() => void ping(serverDraft)} style={styles.testButton}><Feather name="activity" size={15} color={C.muted} /><Text style={styles.testButtonText}>Check connection</Text><View style={[styles.testDot, { backgroundColor: checking ? C.muted : statusColor }]} /></Pressable>
        </View></View>
      </Modal>
    </SafeAreaView>
  );
}

function MessageCard({ message, onLinkPress }: { message: Message; onLinkPress: (_event: unknown, url: string) => boolean }) {
  const user = message.role === 'user';
  const live = message.pending && !message.content ? message.live || 'Sto pensando…' : null;
  return (
    <View style={[styles.messageRow, user && styles.userRow]}>
      {!user ? <View style={styles.avatar}><Text style={styles.avatarLetter}>Q</Text></View> : null}
      <View style={[styles.messageColumn, user && styles.userColumn]}>
        {!user ? <Activity events={message.trace || []} live={live} /> : null}
        <View style={[styles.messageBubble, user && styles.userBubble]}>
          {message.content ? user
            ? <Text selectable style={styles.userText}>{message.content}</Text>
            : <Markdown style={markdownStyles} onLinkPress={(url) => onLinkPress(undefined, url)}>{message.content}</Markdown>
            : null}
          {message.pending && message.content ? <View style={styles.streaming}><View style={styles.streamDot} /><Text style={styles.streamingText}>In streaming</Text></View> : null}
          {message.error ? <Text style={styles.inlineError}>{message.error}</Text> : null}
          {message.canceled ? <Text style={styles.canceledText}>Answer stopped</Text> : null}
        </View>
      </View>
      {user ? <View style={[styles.avatar, styles.userAvatar]}><Feather name="user" size={14} color={C.accent} /></View> : null}
    </View>
  );
}

export default function App() {
  return <SafeAreaProvider><AppContent /></SafeAreaProvider>;
}

const markdownStyles = {
  body: { color: C.text, fontSize: 15, lineHeight: 23 },
  paragraph: { marginTop: 0, marginBottom: 10 },
  heading1: { color: C.text, fontSize: 22, lineHeight: 29, fontWeight: '700' as const, marginTop: 10, marginBottom: 8 },
  heading2: { color: C.text, fontSize: 19, lineHeight: 25, fontWeight: '700' as const, marginTop: 9, marginBottom: 7 },
  heading3: { color: C.text, fontSize: 17, lineHeight: 23, fontWeight: '700' as const, marginTop: 8, marginBottom: 6 },
  strong: { color: '#fff', fontWeight: '700' as const },
  em: { color: '#d6d7dc' },
  link: { color: C.accent, textDecorationLine: 'underline' as const },
  bullet_list: { marginVertical: 5 }, ordered_list: { marginVertical: 5 }, list_item: { marginVertical: 2 },
  code_inline: { color: C.accent, backgroundColor: '#22251e', fontSize: 13 },
  code_block: { color: '#e5e9d8', backgroundColor: '#0b0c0e', borderColor: C.line, borderWidth: 1, borderRadius: 10, padding: 12, fontSize: 13 },
  fence: { color: '#e5e9d8', backgroundColor: '#0b0c0e', borderColor: C.line, borderWidth: 1, borderRadius: 10, padding: 12, fontSize: 13 },
  blockquote: { backgroundColor: '#171a17', borderLeftColor: C.accent, borderLeftWidth: 2, paddingHorizontal: 10, marginLeft: 0 },
  hr: { backgroundColor: C.line, height: 1, marginVertical: 8 },
};

const styles = StyleSheet.create({
  micButton: { width: 36, height: 38, alignItems: 'center', justifyContent: 'center', marginBottom: 1 },
  meter: { width: 5, height: 28, borderRadius: 3, backgroundColor: C.line, justifyContent: 'flex-end', overflow: 'hidden', alignSelf: 'center' },
  meterFill: { width: 5, backgroundColor: C.accent },
  safe: { flex: 1, backgroundColor: C.bg },
  header: { minHeight: 62, paddingHorizontal: 17, flexDirection: 'row', alignItems: 'center', backgroundColor: C.header, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: C.line, gap: 11 },
  brandMark: { width: 31, height: 31, borderRadius: 10, backgroundColor: C.accent, alignItems: 'center', justifyContent: 'center' }, brandLetter: { color: '#171a10', fontWeight: '800', fontSize: 17 },
  headerTitles: { flex: 1, gap: 4 }, brand: { color: C.text, fontSize: 15, fontWeight: '600' }, brandLight: { color: C.muted, fontWeight: '400' }, statusLine: { flexDirection: 'row', alignItems: 'center', gap: 6 }, dot: { width: 6, height: 6, borderRadius: 3 }, statusText: { color: C.muted, fontSize: 10 }, headerIcon: { height: 38, width: 36, alignItems: 'center', justifyContent: 'center' },
  content: { flex: 1 }, scroll: { flex: 1 }, messageList: { paddingHorizontal: 17, paddingTop: 18, paddingBottom: 22, gap: 22 }, emptyMessageList: { flexGrow: 1, justifyContent: 'center' },
  welcome: { width: '100%', maxWidth: 520, alignSelf: 'center', paddingHorizontal: 2 }, heroMark: { width: 49, height: 49, borderRadius: 16, backgroundColor: C.accent, alignItems: 'center', justifyContent: 'center', marginBottom: 19 }, heroLetter: { fontSize: 24, fontWeight: '800', color: '#171a10' }, welcomeTitle: { color: C.text, fontSize: 29, lineHeight: 36, fontWeight: '700', letterSpacing: -0.8 }, welcomeCopy: { color: C.muted, fontSize: 14, lineHeight: 21, marginTop: 10, marginBottom: 24 }, suggestions: { gap: 9 }, suggestion: { minHeight: 48, borderRadius: 14, borderWidth: 1, borderColor: C.line, backgroundColor: '#15171b', paddingHorizontal: 13, flexDirection: 'row', alignItems: 'center', gap: 10 }, suggestionText: { flex: 1, color: '#c5c6cd', fontSize: 12 }, pressed: { opacity: 0.72, transform: [{ scale: 0.99 }] },
  messageRow: { width: '100%', maxWidth: 760, alignSelf: 'center', flexDirection: 'row', gap: 10, alignItems: 'flex-start' }, userRow: { justifyContent: 'flex-end' }, messageColumn: { flex: 1, minWidth: 0, gap: 8 }, userColumn: { flex: Platform.OS === 'web' ? ('none' as unknown as number) : 0, maxWidth: '87%' }, avatar: { width: 29, height: 29, borderRadius: 10, backgroundColor: '#25272d', alignItems: 'center', justifyContent: 'center' }, avatarLetter: { color: C.accent, fontWeight: '800', fontSize: 14 }, userAvatar: { backgroundColor: C.user }, messageBubble: { minWidth: 0 }, userBubble: { backgroundColor: C.panel, borderWidth: 1, borderColor: C.line, borderRadius: 4, paddingHorizontal: 13, paddingVertical: 9 }, userText: { color: C.text, fontSize: 15, lineHeight: 22 }, thinking: { flexDirection: 'row', alignItems: 'center', gap: 9, paddingVertical: 5 }, thinkingText: { color: C.muted, fontSize: 13 }, streaming: { flexDirection: 'row', alignItems: 'center', gap: 6, marginTop: 7 }, streamDot: { width: 6, height: 6, borderRadius: 3, backgroundColor: C.accent }, streamingText: { color: C.dim, fontSize: 10 }, inlineError: { color: C.fail, fontSize: 12, marginTop: 9 }, canceledText: { color: C.dim, fontSize: 11, marginTop: 8 },
  traceBox: { borderWidth: 1, borderColor: '#2d3037', borderRadius: 12, backgroundColor: '#14161a', overflow: 'hidden' }, traceHeading: { minHeight: 43, flexDirection: 'row', alignItems: 'center', paddingHorizontal: 10, gap: 8 }, traceIcon: { width: 22, height: 22, borderRadius: 8, backgroundColor: '#252a1c', alignItems: 'center', justifyContent: 'center' }, traceTitle: { color: '#d8eaa4', fontSize: 11, fontWeight: '600', flex: 1 }, traceCount: { color: C.dim, fontSize: 10 }, traceList: { paddingHorizontal: 10, paddingBottom: 11, gap: 9 }, traceRow: { flexDirection: 'row', gap: 8 }, traceRail: { width: 2, borderRadius: 1, backgroundColor: '#3c424d', marginTop: 3 }, traceRailFail: { backgroundColor: C.fail }, traceRailImportant: { backgroundColor: '#b9d36a' }, traceRowContent: { flex: 1 }, traceRowText: { color: '#a8acb5', fontSize: 11, lineHeight: 16 }, traceImportantText: { color: '#e3e9d1' }, traceFailText: { color: '#ffc1bd' }, traceQuery: { color: '#f0f0f2', fontSize: 11, lineHeight: 16, marginTop: 3 }, traceRationale: { color: C.muted, fontSize: 10, lineHeight: 15, marginTop: 3 }, traceLink: { flexDirection: 'row', alignItems: 'center', gap: 5, marginTop: 4, paddingVertical: 2 }, traceLinkText: { flex: 1, color: C.link, fontSize: 10, lineHeight: 14 }, traceSnippet: { color: C.muted, fontSize: 10, lineHeight: 15, marginTop: 3 }, traceSourceGroup: { gap: 6 }, sourceChips: { gap: 6 }, sourceChip: { flexDirection: 'row', alignItems: 'center', gap: 7, paddingVertical: 7, paddingHorizontal: 9, borderRadius: 9, borderColor: '#39402d', borderWidth: 1, backgroundColor: '#1a1e16' }, sourceChipText: { color: '#d8eaa4', fontSize: 10, flex: 1 },
  composerWrap: { paddingHorizontal: 13, paddingTop: 7, backgroundColor: C.bg }, composer: { minHeight: 55, maxHeight: 150, borderWidth: 1, borderColor: '#383b43', backgroundColor: C.panel, borderRadius: 18, flexDirection: 'row', alignItems: 'flex-end', paddingLeft: 13, paddingRight: 7, paddingTop: 7, paddingBottom: 7, gap: 8 }, input: { flex: 1, maxHeight: 128, minHeight: 37, paddingTop: 8, paddingBottom: 7, color: C.text, fontSize: 15, lineHeight: 21 }, sendButton: { width: 38, height: 38, borderRadius: 12, backgroundColor: C.accent, alignItems: 'center', justifyContent: 'center', marginBottom: 1 }, sendDisabled: { opacity: 0.42 }, composerFoot: { minHeight: 25, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6 }, composerHint: { color: C.dim, fontSize: 10 }, modelTag: { color: '#8a8d95', backgroundColor: '#202126', borderRadius: 5, overflow: 'hidden', paddingHorizontal: 5, paddingVertical: 2, fontSize: 9, fontWeight: '600' },
  connectionWarning: { alignSelf: 'center', flexDirection: 'row', alignItems: 'center', gap: 8, borderRadius: 10, borderWidth: 1, borderColor: '#493133', backgroundColor: '#23191b', paddingHorizontal: 12, paddingVertical: 9 }, connectionWarningText: { color: C.fail, fontSize: 11 },
  modalScrim: { flex: 1, justifyContent: 'flex-end', backgroundColor: '#0009' }, sheet: { paddingHorizontal: 21, paddingTop: 12, paddingBottom: 26, borderTopLeftRadius: 24, borderTopRightRadius: 24, backgroundColor: '#191b20', borderTopWidth: 1, borderColor: '#34363d' }, sheetHandle: { width: 38, height: 4, borderRadius: 2, backgroundColor: '#41434a', alignSelf: 'center', marginBottom: 21 }, sheetTop: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 22 }, sheetTitle: { color: C.text, fontSize: 21, fontWeight: '700' }, sheetCaption: { color: C.muted, fontSize: 12, marginTop: 4 }, closeButton: { width: 34, height: 34, alignItems: 'center', justifyContent: 'center', borderRadius: 11, backgroundColor: '#23252b' }, fieldLabel: { color: '#d7d8dd', fontSize: 12, fontWeight: '600', marginBottom: 8 }, serverInput: { height: 48, borderRadius: 12, borderWidth: 1, borderColor: '#3a3d45', backgroundColor: '#111216', color: C.text, paddingHorizontal: 12, fontSize: 12 }, privateNote: { flexDirection: 'row', gap: 9, alignItems: 'flex-start', marginTop: 14, padding: 11, borderRadius: 11, backgroundColor: '#1e2118' }, privateNoteText: { flex: 1, color: '#b8c2ad', fontSize: 11, lineHeight: 17 }, saveButton: { minHeight: 48, borderRadius: 13, marginTop: 18, backgroundColor: C.accent, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8 }, saveButtonText: { color: '#171a10', fontSize: 13, fontWeight: '700' }, testButton: { minHeight: 42, flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 3, marginTop: 7 }, testButtonText: { color: C.muted, fontSize: 11, flex: 1 }, testDot: { width: 7, height: 7, borderRadius: 4 },
});
