import { fetch as expoFetch } from 'expo/fetch';

export type ChatMessage = { role: 'user' | 'assistant'; content: string };
export type StreamEvent = Record<string, unknown> & { type?: string; text?: string };

export function normalizeBaseUrl(value: string) {
  return value.trim().replace(/\/+$/, '');
}

export async function checkServer(baseUrl: string, signal?: AbortSignal) {
  const response = await expoFetch(`${normalizeBaseUrl(baseUrl)}/health`, { signal });
  if (!response.ok) throw new Error(`Server not ready (HTTP ${response.status}).`);
  return response.json() as Promise<{ status?: string; [key: string]: unknown }>;
}

export async function streamChat(
  baseUrl: string,
  messages: ChatMessage[],
  onEvent: (event: StreamEvent) => void,
  signal: AbortSignal,
  mode: 'text' | 'voice' = 'text',
  conversation = '',
) {
  const response = await expoFetch(`${normalizeBaseUrl(baseUrl)}/api/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify({ messages: messages.slice(-12), mode, conversation }),
    signal,
  });

  if (!response.ok) {
    const body = await response.text().catch(() => '');
    let message = `Request failed (HTTP ${response.status}).`;
    try { message = JSON.parse(body).error || message; } catch { if (body) message = body.slice(0, 300); }
    throw new Error(message);
  }
  if (!response.body) throw new Error('The server did not open the token stream.');

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let receivedDone = false;
  const consume = (frame: string) => {
    const data = frame.split(/\r?\n/).filter((line) => line.startsWith('data:')).map((line) => line.slice(5).trimStart()).join('\n');
    if (!data) return;
    const event = JSON.parse(data) as StreamEvent;
    onEvent(event);
    if (event.type === 'done') receivedDone = true;
    if (event.type === 'error') throw new Error(String(event.message || 'Error while answering.'));
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let boundary = buffer.match(/\r?\n\r?\n/);
      while (boundary && boundary.index !== undefined) {
        const frame = buffer.slice(0, boundary.index);
        buffer = buffer.slice(boundary.index + boundary[0].length);
        consume(frame);
        boundary = buffer.match(/\r?\n\r?\n/);
      }
    }
    buffer += decoder.decode();
    if (buffer.trim()) consume(buffer);
  } finally {
    reader.releaseLock();
  }
  if (!receivedDone) throw new Error('The stream was interrupted before the end. Try again.');
}

/** Error reported by the server: retrying is pointless. */
export class AnswerError extends Error {}

export type Turn = { messages: ChatMessage[]; conversation: string; turn: string; bot?: string };

/**
 * Follows an answer the PC generates on its own. If the connection drops (app in the background, network),
 * it resumes from where it was with /api/chat/resume. `resume`: the request had already been sent.
 * `attempt` creates the signal for each attempt; `pause` waits until a retry is worthwhile.
 */
export async function followChat(
  baseUrl: string,
  request: Turn,
  onEvent: (event: StreamEvent) => void,
  signal: AbortSignal,
  options: { resume?: boolean; attempt: () => AbortController; pause: () => Promise<void>; doFetch?: typeof expoFetch },
) {
  const doFetch = options.doFetch || expoFetch;
  const base = normalizeBaseUrl(baseUrl);
  let received = 0;
  let resume = !!options.resume;
  let failures = 0;
  while (true) {
    if (signal.aborted) throw new Error('canceled');
    const attempt = options.attempt();
    const stop = () => attempt.abort();
    signal.addEventListener('abort', stop);
    const before = received;
    try {
      const response = await doFetch(`${base}${resume ? '/api/chat/resume' : '/api/chat'}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
        body: JSON.stringify(resume ? { turn: request.turn, after: received } : { messages: request.messages.slice(-12), mode: 'text', conversation: request.conversation, turn: request.turn, ...(request.bot ? { bot: request.bot } : {}) }),
        signal: attempt.signal,
      });
      resume = true;
      if (response.status === 404) throw new AnswerError('The answer is no longer on the PC. Send the message again.');
      if (!response.ok) throw new AnswerError(`Request failed (HTTP ${response.status}).`);
      if (!response.body) throw new Error('The server did not open the token stream.');
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const frames = buffer.split(/\r?\n\r?\n/);
        buffer = frames.pop() || '';
        for (const frame of frames) {
          const data = frame.split(/\r?\n/).filter((line) => line.startsWith('data:')).map((line) => line.slice(5).trimStart()).join('\n');
          if (!data) continue;
          const event = JSON.parse(data) as StreamEvent;
          received += 1;
          if (event.type === 'error') throw new AnswerError(String(event.message || 'Error while answering.'));
          if (event.type === 'canceled') throw new AnswerError('Answer stopped.');
          onEvent(event);
          if (event.type === 'done') return;
        }
      }
      throw new Error('The stream was interrupted before the end.');
    } catch (error) {
      if (signal.aborted || error instanceof AnswerError) throw error;
      // The first request may have reached the PC even if the answer got lost: we try to resume.
      resume = true;
      failures = received > before ? 0 : failures + 1;
      if (failures > 5) throw new Error('The PC is not reachable. The answer keeps going there: reopen the app to resume it.');
      await options.pause();
    } finally {
      signal.removeEventListener('abort', stop);
    }
  }
}

export async function cancelChat(baseUrl: string, turn: string) {
  await expoFetch(`${normalizeBaseUrl(baseUrl)}/api/chat/cancel`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ turn }) });
}
