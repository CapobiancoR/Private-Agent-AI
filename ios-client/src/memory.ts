import { fetch as expoFetch } from 'expo/fetch';
import { normalizeBaseUrl } from './chat';

export type Fact = { id: number; text: string };

/** The shared memory lives on the PC; every call returns the updated facts. */
export async function memory(server: string, body: object = {}) {
  const response = await expoFetch(`${normalizeBaseUrl(server)}/api/memory`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const data = await response.json() as { facts?: Fact[]; error?: string };
  if (!response.ok || !data.facts) throw new Error(data.error || `Request failed (HTTP ${response.status}).`);
  return data.facts;
}
