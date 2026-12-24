import { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Keyboard } from 'react-native';
import { report, transcribe } from './voice';
import VoiceIO from '../modules/voice-io';

/** Dictation into the text field: the words appear as you speak. Used by chat and Coding. */
export function useDictation(server: string, input: string, setInput: (text: string) => void) {
  const [dictation, setDictation] = useState<'off' | 'recording' | 'transcribing'>('off');
  const [micLevel, setMicLevel] = useState(0);
  const beforeDictation = useRef('');
  const active = useRef(false);

  const startDictation = useCallback(async () => {
    try {
      if (!(await VoiceIO.requestPermission())) { Alert.alert('Microfono', 'Allow the microphone in Settings > Private Agent.'); return; }
      Keyboard.dismiss();
      await VoiceIO.start(false);
      active.current = true;
      beforeDictation.current = input.trim();
      setMicLevel(0);
      setDictation('recording');
    } catch (error) {
      report(server, `start failed: ${error instanceof Error ? error.message : error}`);
      Alert.alert('Microfono', error instanceof Error ? error.message : 'Microphone not available.');
    }
  }, [input, server]);

  // While dictating, transcribe what has been said so far and show it in the input line.
  useEffect(() => {
    if (dictation !== 'recording') return;
    let alive = true;
    let busy = false;
    const abort = new AbortController();
    const subscriptions = [
      VoiceIO.addListener('onLevel', ({ level }) => setMicLevel(level)),
      VoiceIO.addListener('onError', ({ message }) => {
        active.current = false;
        void VoiceIO.diagnostics().then((diag) => report(server, diag)).finally(() => VoiceIO.stop());
        setDictation('off');
        Alert.alert('Microfono', message);
      }),
    ];
    const timer = setInterval(async () => {
      if (busy) return;
      busy = true;
      try {
        const audio = await VoiceIO.snapshot();
        if (audio && alive) {
          const { text } = await transcribe(server, audio, abort.signal);
          const before = beforeDictation.current;
          if (alive && text) setInput(before ? `${before} ${text}` : text);
        }
      } catch { /* the final transcription reports errors */ } finally { busy = false; }
    }, 900);
    return () => {
      alive = false;
      abort.abort();
      clearInterval(timer);
      subscriptions.forEach((subscription) => subscription.remove());
    };
  }, [dictation, server, setInput]);

  const endDictation = useCallback(async (keep: boolean) => {
    if (!keep) { active.current = false; await VoiceIO.stop(); setDictation('off'); setInput(beforeDictation.current); return; }
    setDictation('transcribing');
    try {
      const diag = await VoiceIO.diagnostics();
      const audio = await VoiceIO.finishRecording();
      active.current = false;
      if (!audio) {
        report(server, diag);
        Alert.alert('Dictation', 'The microphone recorded no audio.');
        return;
      }
      const { text } = await transcribe(server, audio, undefined, diag);
      const before = beforeDictation.current;
      if (text) setInput(before ? `${before} ${text}` : text);
      else Alert.alert('Dictation', 'I did not understand any words.');
    } catch (error) {
      Alert.alert('Dictation', error instanceof Error ? error.message : 'Transcription failed.');
    } finally { setDictation('off'); }
  }, [server, setInput]);

  // Leaving the screen while recording must release the microphone.
  useEffect(() => () => { if (active.current) { active.current = false; void VoiceIO.stop(); } }, []);

  return { dictation, micLevel, startDictation, endDictation };
}
