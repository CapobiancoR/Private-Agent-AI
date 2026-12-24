// Android: voice is not available yet. The native module exists only for iOS (web uses Web Audio).
const unavailable = async () => {
  throw new Error('Voice is not available on Android yet.');
};

export default {
  requestPermission: async () => false,
  start: unavailable,
  finishRecording: async () => null,
  snapshot: async () => null,
  diagnostics: async () => 'android: voice not available',
  play: unavailable,
  stopPlayback: async () => {},
  stop: async () => {},
  addListener: () => ({ remove() {} }),
};
