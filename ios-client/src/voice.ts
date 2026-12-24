import { fetch as expoFetch } from 'expo/fetch';
import { normalizeBaseUrl } from './chat';

async function post(baseUrl: string, path: string, body: object, signal?: AbortSignal) {
  const response = await expoFetch(`${normalizeBaseUrl(baseUrl)}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok) {
    const error = await response.json().catch(() => null) as { error?: string } | null;
    throw new Error(error?.error || `Voice not available (HTTP ${response.status}).`);
  }
  return response;
}

export async function transcribe(baseUrl: string, wavBase64: string, signal?: AbortSignal, diag?: string) {
  const response = await post(baseUrl, '/api/stt', { audio: wavBase64, diag }, signal);
  return response.json() as Promise<{ text: string; lang: string }>;
}

export async function synthesize(baseUrl: string, text: string, lang: string, signal?: AbortSignal) {
  const response = await post(baseUrl, '/api/tts', { text, lang }, signal);
  const bytes = new Uint8Array(await response.arrayBuffer());
  let binary = '';
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(binary);
}

/** Writes the microphone's state in the PC log (no audio, no text), to find out why it is silent. */
export function report(baseUrl: string, diag: string) {
  post(baseUrl, '/api/stt', { audio: '', diag }).catch(() => undefined);
}

/** Text as it should be heard: no Markdown, links or citation numbers. */
export function speakable(text: string) {
  return text
    .replace(/```[\s\S]*?(```|$)/g, ' ')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/\[\d+\]/g, '')
    .replace(/https?:\/\/\S+/g, '')
    .replace(/[*_`#>|]/g, '')
    .replace(/[\u3000-\u9fff]+/g, '') // the model sometimes slips Chinese characters in; no voice can read them
    .replace(/\s+/g, ' ')
    .trim();
}

/** Splits off the complete sentences, so that speech can start while the answer is still streaming. */
export function takeSentences(buffer: string): [string[], string] {
  const sentences: string[] = [];
  const boundary = /[.!?…:;]\s+|\n+/g;
  let start = 0;
  for (let match = boundary.exec(buffer); match; match = boundary.exec(buffer)) {
    const end = match.index + match[0].length;
    if (end - start < 25) continue;
    sentences.push(buffer.slice(start, end));
    start = end;
  }
  return [sentences, buffer.slice(start)];
}
