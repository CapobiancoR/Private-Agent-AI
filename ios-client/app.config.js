// Personal values (bundle id, Apple team, server address) live in `.env.local`, which is not in the repo.
// See `.env.example`. Without `.env.local` the app uses placeholder values.
const fs = require('fs');
const path = require('path');

function localEnv() {
  try {
    const text = fs.readFileSync(path.join(__dirname, '.env.local'), 'utf8');
    for (const line of text.split(/\r?\n/)) {
      const match = line.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$/);
      if (match && !(match[1] in process.env)) process.env[match[1]] = match[2].replace(/^["']|["']$/g, '');
    }
  } catch {
    // no .env.local: the defaults stay
  }
}
localEnv();

module.exports = ({ config }) => ({
  ...config,
  ios: {
    ...config.ios,
    bundleIdentifier: process.env.PA_BUNDLE_ID || config.ios.bundleIdentifier,
    ...(process.env.PA_APPLE_TEAM_ID ? { appleTeamId: process.env.PA_APPLE_TEAM_ID } : {}),
  },
});
