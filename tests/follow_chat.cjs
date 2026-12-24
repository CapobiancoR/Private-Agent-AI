// The real client (ios-client/src/chat.ts) against the real bridge: connection dropped halfway and resumed.
//   node tests/follow_chat.cjs
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');
const root = path.resolve(__dirname, '..');
const ts = require(path.join(root, 'ios-client/node_modules/typescript'));

const source = fs.readFileSync(path.join(root, 'ios-client/src/chat.ts'), 'utf8');
const loaded = { exports: {} };
new Function('require', 'module', 'exports', ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText)(
  () => ({ fetch }), loaded, loaded.exports);
const { followChat, cancelChat, AnswerError } = loaded.exports;

(async () => {
  const bridge = spawn('python', ['-B', path.join(__dirname, 'fake_bridge.py')]);
  try {
    const port = await new Promise((resolve) => bridge.stdout.once('data', (data) => resolve(String(data).trim().split(/\s/)[0])));
    const url = `http://127.0.0.1:${port}`;
    const request = (turn) => ({ messages: [{ role: 'user', content: 'ciao' }], conversation: 'c', turn });
    let attempts = 0;
    let current;
    let text = '';
    const options = { attempt: () => { attempts += 1; return (current = new AbortController()); }, pause: async () => {}, doFetch: fetch };

    await followChat(url, request('turno-node-1'), (event) => {
      if (event.type !== 'token') return;
      text += event.text;
      if (attempts === 1 && text === 'uno due ') current.abort(); // the phone goes to the background
    }, new AbortController().signal, options);
    assert.strictEqual(text, 'uno due tre quattro cinque ');
    assert.strictEqual(attempts, 2);

    // Riapertura dell'app: si riparte da zero sullo stesso turno.
    let again = '';
    await followChat(url, request('turno-node-1'), (event) => { again += event.text || ''; }, new AbortController().signal, { ...options, resume: true });
    assert.strictEqual(again, text);

    await assert.rejects(followChat(url, request('turn-never-seen'), () => {}, new AbortController().signal, { ...options, resume: true }), AnswerError);

    await assert.rejects(followChat(url, request('turno-node-2'), (event) => { if (event.type === 'token') void cancelChat(url, 'turno-node-2'); },
      new AbortController().signal, options), /interrotta/);
    console.log('OK: ripresa, riapertura, turno sconosciuto, annullamento');
  } finally {
    bridge.kill();
  }
})().catch((error) => { console.error(error); process.exit(1); });
