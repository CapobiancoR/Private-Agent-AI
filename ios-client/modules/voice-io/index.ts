import { requireNativeModule } from 'expo';

type Events = {
  onSpeechStart: () => void;
  onUtterance: (event: { audio: string }) => void;
  onLevel: (event: { level: number }) => void;
  onPlaybackIdle: () => void;
  onError: (event: { message: string }) => void;
};

type VoiceIOModule = {
  requestPermission(): Promise<boolean>;
  /** conversation = true: detect phrases and emit onUtterance. false: record until finishRecording. */
  start(conversation: boolean): Promise<void>;
  finishRecording(): Promise<string | null>;
  /** Dictation only: what has been recorded so far, without stopping. */
  snapshot(): Promise<string | null>;
  diagnostics(): Promise<string>;
  play(wavBase64: string): Promise<void>;
  stopPlayback(): Promise<void>;
  stop(): Promise<void>;
  addListener<K extends keyof Events>(name: K, listener: Events[K]): { remove(): void };
};

export default requireNativeModule<VoiceIOModule>('VoiceIO');
