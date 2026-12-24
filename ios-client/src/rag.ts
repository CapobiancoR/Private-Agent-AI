import { fetch as expoFetch } from 'expo/fetch';
import { normalizeBaseUrl } from './chat';

export type Profile = { id: string; name: string; when: string; parser: string };
export type Bot = { id: string; name: string; profile: string; purpose: string; instructions: string; documents: number; chunks: number; running: number; failed: number };
export type Doc = { id: string; name: string; size: number; chunks: number; run: string; progress: number; message: string };
export type RagState = { url: string; has_key: boolean; online: boolean; profiles: Profile[]; kbs: Bot[]; documents?: Doc[]; error?: string };

/** Knowledge bases (and the bots that come from them) live on the PC: here they are only managed. */
export async function rag(server: string, body: object = {}) {
  const response = await expoFetch(`${normalizeBaseUrl(server)}/api/rag`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const text = await response.text();
  let data: RagState & { error?: string };
  try { data = JSON.parse(text); } catch {
    // Non-JSON answer: usually the server on the PC is an old version (404 "Not found") or behind a proxy.
    throw new Error(response.status === 404 ? 'The server on the PC does not have the Documents section yet: update it and restart it.' : `Invalid answer from the PC (HTTP ${response.status}).`);
  }
  if (!response.ok) throw new Error(data.error || `Request failed (HTTP ${response.status}).`);
  return data;
}
