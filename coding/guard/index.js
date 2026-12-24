// Idle-loop check: when Qwen repeats itself, fails repeatedly or piles up steps without concluding,
// a reminder is appended to the tool result (not to the system prompt, so the cache stays valid).
import { appendFileSync } from 'node:fs';

const NOTES = {
  repeat: 'You already made this exact call several times. Do not repeat it: change approach or ask the user.',
  errors: 'Three errors in a row. Stop and re-read the error: the first suspect is your own command. Check the project README and scripts/, or ask the user.',
  long: 'Many steps without concluding. Before continuing write: goal, what you already did, what is missing, and the shortest step to finish. If you need information from the user, ask for it.',
};
const sessions = new Map();
const debug = (value) => { if (process.env.CODING_BENCH) appendFileSync(process.env.CODING_BENCH + '/guard.log', value + '\n'); };

function failed(event) {
  if (event.status === 'error') return true;
  const text = JSON.stringify(event.result ?? '').slice(0, 20000);
  return /Command exited with code [1-9]|"exit(Code)?":\s*[1-9]/.test(text);
}

export function judge(state, call, bad) {
  state.total += 1;
  state.seen.set(call, (state.seen.get(call) || 0) + 1);
  state.errors = bad ? state.errors + 1 : 0;
  if (state.seen.get(call) === 3) return NOTES.repeat;
  if (state.errors === 3) { state.errors = 0; return NOTES.errors; }
  if (state.total % 25 === 0) return NOTES.long;
  return '';
}

function annotate(result, note) {
  const text = `\n\n[method check] ${note}`;
  if (typeof result === 'string') return result + text;
  if (Array.isArray(result?.content)) return { ...result, content: [...result.content, { type: 'text', text }] };
  if (typeof result?.output === 'string') return { ...result, output: result.output + text };
  return result;
}

export default {
  id: 'controllo-metodo',
  async setup(ctx) {
    debug('caricato');
    await ctx.tool.hook('execute.after', (event) => {
      debug(`${Object.keys(event).join(',')} | result: ${event.result && typeof event.result === 'object' ? Object.keys(event.result).join(',') : typeof event.result}`);
      const id = event.sessionID || 'x';
      const state = sessions.get(id) || { total: 0, errors: 0, seen: new Map() };
      sessions.set(id, state);
      const note = judge(state, `${event.tool ?? event.name}:${JSON.stringify(event.input ?? null).slice(0, 500)}`, failed(event));
      if (note && event.status === 'completed') { event.result = annotate(event.result, note); debug('richiamo: ' + note.slice(0, 40)); }
    });
  },
};
