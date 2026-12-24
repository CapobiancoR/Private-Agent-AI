import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Modal, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { Feather } from '@expo/vector-icons';
import VoiceIO from '../modules/voice-io';
import { ChatMessage, streamChat } from './chat';
import { liveLabel, spokenLabel } from './Activity';
import { C } from './theme';
import { report, speakable, synthesize, takeSentences, transcribe } from './voice';

type State = 'starting' | 'listening' | 'hearing' | 'thinking' | 'speaking' | 'error';
const LABELS: Record<State, string> = {
  starting: 'Starting the microphone…', listening: 'Ti ascolto', hearing: 'Ti ascolto…',
  thinking: 'Sto pensando…', speaking: 'Just speak to interrupt me', error: 'Something went wrong',
};

type Props = {
  server: string;
  conversation: string;
  history: ChatMessage[];
  onTurn: (user: string, assistant: string) => void;
  onClose: () => void;
};

/** Continuous spoken conversation: listen, answer aloud sentence by sentence, stop as soon as the user talks. */
export function VoiceMode({ conversation, server, history, onTurn, onClose }: Props) {
  const [state, setState] = useState<State>('starting');
  const [heard, setHeard] = useState('');
  const [reply, setReply] = useState('');
  const [detail, setDetail] = useState('');
  const [level, setLevel] = useState(0);
  const historyRef = useRef<ChatMessage[]>([...history]);
  const abortRef = useRef<AbortController | null>(null);
  const turnRef = useRef(0);
  const doneRef = useRef(true);
  const pendingRef = useRef<{ user: string; assistant: string } | null>(null);
  // A question cut off before any answer: it is asked again together with what the user adds.
  const carryRef = useRef('');
  const idleRef = useRef(true);

  // Keeps what was said so far, also when the user interrupts.
  const commit = useCallback(() => {
    const turn = pendingRef.current;
    pendingRef.current = null;
    if (!turn) return;
    if (!turn.assistant.trim()) { carryRef.current = turn.user; return; }
    historyRef.current.push({ role: 'user', content: turn.user }, { role: 'assistant', content: turn.assistant });
    onTurn(turn.user, turn.assistant);
  }, [onTurn]);

  const interrupt = useCallback(() => {
    turnRef.current += 1;
    abortRef.current?.abort();
    abortRef.current = null;
    doneRef.current = true;
    void VoiceIO.stopPlayback();
    commit();
  }, [commit]);

  const answer = useCallback(async (audio: string) => {
    interrupt();
    const turn = turnRef.current;
    const current = () => turn === turnRef.current;
    const controller = new AbortController();
    abortRef.current = controller;
    doneRef.current = false;
    setState('thinking');
    setDetail('');
    try {
      const heardNow = await transcribe(server, audio, controller.signal);
      if (!current()) return;
      const lang = heardNow.lang;
      // Noise that stopped a search leaves the previous question to be answered.
      const text = [carryRef.current, heardNow.text].filter(Boolean).join(' ');
      carryRef.current = '';
      if (!text) { doneRef.current = true; setState('listening'); return; }
      setHeard(text);
      setReply('');
      pendingRef.current = { user: text, assistant: '' };

      let buffer = '';
      let full = '';
      let spoken = Promise.resolve();
      let queued = 0;
      const say = (sentence: string) => {
        const clean = speakable(sentence);
        if (!clean) return;
        queued += 1;
        // Synthesise ahead, play strictly in order.
        const wav = synthesize(server, clean, lang, controller.signal);
        wav.catch(() => undefined);
        spoken = spoken.then(async () => {
          const data = await wav;
          if (!current()) return;
          idleRef.current = false;
          await VoiceIO.play(data);
          setState('speaking');
        });
        spoken.catch(() => undefined);
      };

      const announced = new Set<string>();
      await streamChat(server, [...historyRef.current, { role: 'user', content: text }], (event) => {
        if (!current()) return;
        if (event.type === 'token') {
          const token = String(event.text || '');
          full += token;
          buffer += token;
          pendingRef.current = { user: text, assistant: full };
          setReply(full);
          setDetail('');
          const [sentences, rest] = takeSentences(buffer);
          buffer = rest;
          sentences.forEach(say);
        } else if (event.type === 'activity') {
          const label = liveLabel(event);
          if (label) setDetail(label);
          // Say aloud what is being done, once per step.
          const spokenStep = spokenLabel(event, lang);
          if (spokenStep && !announced.has(String(event.kind))) {
            announced.add(String(event.kind));
            say(spokenStep);
          }
        }
      }, controller.signal, 'voice', conversation);
      say(buffer);
      await spoken;
      if (!current()) return;
      commit();
      doneRef.current = true;
      if (!queued || idleRef.current) setState('listening');
      void VoiceIO.diagnostics().then((diag) => report(server, diag));
    } catch (error) {
      if (!current() || controller.signal.aborted) return;
      doneRef.current = true;
      setDetail(error instanceof Error ? error.message : 'Error');
      setState('error');
    }
  }, [commit, interrupt, server]);

  // The listeners are registered once; this ref lets them reach the latest callbacks.
  const handlers = useRef({ answer, interrupt });
  handlers.current = { answer, interrupt };

  useEffect(() => {
    let alive = true;
    const subscriptions = [
      VoiceIO.addListener('onSpeechStart', () => {
        handlers.current.interrupt();
        setState('hearing');
        void VoiceIO.diagnostics().then((diag) => report(server, `speech ${diag}`));
      }),
      VoiceIO.addListener('onUtterance', ({ audio }) => { void handlers.current.answer(audio); }),
      VoiceIO.addListener('onLevel', ({ level: value }) => setLevel(value)),
      VoiceIO.addListener('onPlaybackIdle', () => { idleRef.current = true; if (doneRef.current) setState('listening'); }),
      VoiceIO.addListener('onError', ({ message }) => { setDetail(message); setState('error'); }),
    ];
    (async () => {
      try {
        if (!(await VoiceIO.requestPermission())) throw new Error('Allow the microphone in Settings > Private Agent.');
        if (!alive) return;
        await VoiceIO.start(true);
        if (alive) setState('listening');
        else await VoiceIO.stop();
        setTimeout(() => { if (alive) void VoiceIO.diagnostics().then((diag) => report(server, diag)); }, 5000);
      } catch (error) {
        setDetail(error instanceof Error ? error.message : 'Microphone not available');
        report(server, `start failed: ${error instanceof Error ? error.message : error}`);
        setState('error');
      }
    })();
    return () => {
      alive = false;
      subscriptions.forEach((subscription) => subscription.remove());
      handlers.current.interrupt();
      void VoiceIO.stop();
    };
  }, []);

  const size = 150 + Math.round((state === 'listening' || state === 'hearing' ? level : 0) * 60);
  return (
    <Modal visible animationType="slide" onRequestClose={onClose}>
      <View style={styles.screen}>
        <View style={styles.orbArea}>
          <Pressable onPress={() => { if (state === 'speaking' || state === 'thinking') { interrupt(); setState('listening'); } }} accessibilityLabel="Interrompi">
            <View style={[styles.orb, { width: size, height: size, borderRadius: size / 2 }, state === 'thinking' && styles.orbThinking, state === 'speaking' && styles.orbSpeaking, state === 'error' && styles.orbError]} />
          </Pressable>
        </View>
        <Text style={styles.label}>{LABELS[state]}</Text>
        {detail ? <Text numberOfLines={2} style={styles.detail}>{detail}</Text> : null}
        <ScrollView style={styles.captions} contentContainerStyle={styles.captionsContent}>
          {heard ? <Text style={styles.heard}>{heard}</Text> : null}
          {reply ? <Text style={styles.reply}>{speakable(reply)}</Text> : null}
        </ScrollView>
        <Pressable onPress={onClose} style={styles.close} accessibilityLabel="Close the voice conversation">
          <Feather name="x" size={26} color={C.text} />
        </Pressable>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: C.bg, alignItems: 'center', paddingTop: 90, paddingBottom: 44, paddingHorizontal: 24 },
  orbArea: { height: 230, alignItems: 'center', justifyContent: 'center' },
  orb: { backgroundColor: C.accent },
  orbThinking: { opacity: 0.35 },
  orbSpeaking: { backgroundColor: C.link },
  orbError: { backgroundColor: C.fail },
  label: { color: C.text, fontSize: 17, fontWeight: '600', marginTop: 8 },
  detail: { color: C.muted, fontSize: 13, textAlign: 'center', marginTop: 6 },
  captions: { flex: 1, alignSelf: 'stretch', marginVertical: 20 },
  captionsContent: { gap: 12 },
  heard: { color: C.muted, fontSize: 14, lineHeight: 20, textAlign: 'center' },
  reply: { color: C.text, fontSize: 16, lineHeight: 24, textAlign: 'center' },
  close: { width: 60, height: 60, borderRadius: 30, backgroundColor: C.panel2, alignItems: 'center', justifyContent: 'center' },
});
