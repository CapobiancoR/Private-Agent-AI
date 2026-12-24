// Desktop version of the voice module: microphone and playback with Web Audio.
type Events = {
  onSpeechStart: () => void;
  onUtterance: (event: { audio: string }) => void;
  onLevel: (event: { level: number }) => void;
  onPlaybackIdle: () => void;
  onError: (event: { message: string }) => void;
};

const listeners: { [K in keyof Events]: Set<Events[K]> } = {
  onSpeechStart: new Set(), onUtterance: new Set(), onLevel: new Set(), onPlaybackIdle: new Set(), onError: new Set(),
};
const emit = <K extends keyof Events>(name: K, ...args: Parameters<Events[K]>) =>
  listeners[name].forEach((listener) => (listener as (...values: unknown[]) => void)(...args));

let stream: MediaStream | null = null;
let input: AudioContext | null = null;
let output: AudioContext | null = null;
let chunks: Float32Array[] = [];
let queue: AudioBufferSourceNode[] = [];
let playAt = 0;
let speaking = 0;
let silence = 0;

/** 16-bit mono WAV in base64, the format the server expects. */
function wav(parts: Float32Array[], rate: number) {
  const samples = parts.reduce((total, part) => total + part.length, 0);
  const view = new DataView(new ArrayBuffer(44 + samples * 2));
  const text = (at: number, value: string) => [...value].forEach((char, i) => view.setUint8(at + i, char.charCodeAt(0)));
  text(0, 'RIFF'); view.setUint32(4, 36 + samples * 2, true); text(8, 'WAVEfmt ');
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, rate, true); view.setUint32(28, rate * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  text(36, 'data'); view.setUint32(40, samples * 2, true);
  let at = 44;
  for (const part of parts) for (const value of part) { view.setInt16(at, Math.max(-1, Math.min(1, value)) * 0x7fff, true); at += 2; }
  const bytes = new Uint8Array(view.buffer);
  let binary = '';
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(binary);
}

function release() {
  stream?.getTracks().forEach((track) => track.stop());
  void input?.close();
  stream = null; input = null; chunks = []; speaking = 0; silence = 0;
}

async function stopPlayback() {
  queue.forEach((source) => { source.onended = null; source.stop(); });
  queue = []; playAt = 0;
}

export default {
  async requestPermission() {
    try { (await navigator.mediaDevices.getUserMedia({ audio: true })).getTracks().forEach((track) => track.stop()); return true; } catch { return false; }
  },
  async start(conversation: boolean) {
    release();
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } });
    input = new AudioContext({ sampleRate: 16000 });
    const processor = input.createScriptProcessor(2048, 1, 1);
    processor.onaudioprocess = (event) => {
      const data = new Float32Array(event.inputBuffer.getChannelData(0));
      const level = Math.sqrt(data.reduce((sum, value) => sum + value * value, 0) / data.length);
      emit('onLevel', { level: Math.min(1, level * 8) });
      chunks.push(data);
      if (!conversation) return;
      // End of sentence: a bit of speech followed by about a second of silence.
      const seconds = data.length / 16000;
      if (level > 0.02) {
        if (speaking === 0) emit('onSpeechStart');
        speaking += seconds; silence = 0;
      } else if (speaking > 0) silence += seconds;
      else if (chunks.length > 4) chunks.shift();
      if (speaking > 0.3 && silence > 0.9) {
        const audio = wav(chunks, 16000);
        chunks = []; speaking = 0; silence = 0;
        emit('onUtterance', { audio });
      }
    };
    input.createMediaStreamSource(stream).connect(processor);
    processor.connect(input.destination);
  },
  async finishRecording() {
    const audio = chunks.length ? wav(chunks, 16000) : null;
    release();
    return audio;
  },
  async snapshot() { return chunks.length ? wav(chunks, 16000) : null; },
  async diagnostics() { return `web: ${chunks.length} blocchi`; },
  async play(wavBase64: string) {
    output ??= new AudioContext();
    await output.resume();
    const bytes = Uint8Array.from(atob(wavBase64), (char) => char.charCodeAt(0));
    const source = output.createBufferSource();
    source.buffer = await output.decodeAudioData(bytes.buffer);
    source.connect(output.destination);
    playAt = Math.max(playAt, output.currentTime);
    source.start(playAt);
    playAt += source.buffer.duration;
    queue.push(source);
    source.onended = () => { queue = queue.filter((item) => item !== source); if (!queue.length) emit('onPlaybackIdle'); };
  },
  stopPlayback,
  async stop() { release(); await stopPlayback(); },
  addListener<K extends keyof Events>(name: K, listener: Events[K]) {
    listeners[name].add(listener);
    return { remove: () => { listeners[name].delete(listener); } };
  },
};
