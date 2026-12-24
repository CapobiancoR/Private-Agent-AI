# Private Agent (mobile app)

Native app (Expo / React Native) to chat with the model running on your computer: token streaming,
live web-search activity and clickable sources. The history stays on the phone. The same code builds the desktop UI and the Android app.

## Connecting (also away from home)

On start the app offers the address in `EXPO_PUBLIC_DEFAULT_SERVER` (`.env.local` file, see `.env.example`); you can change it in the app, for example `http://your-pc.your-tailnet.ts.net:8090`. Traffic goes through Tailscale (encrypted),
and the bridge accepts on that address only devices of the same account; the raw model API is not exposed.
HTTP is allowed only towards `*.ts.net` (see `app.json`).

You need: Tailscale running on the phone, the computer on and not sleeping, model and bridge started:

```powershell
powershell -ExecutionPolicy Bypass -File start-server.ps1 -Background -Mtp
```
```powershell
powershell -ExecutionPolicy Bypass -File start-web.ps1
```

On Linux and macOS use `./start.sh`. `start-web.ps1` also starts Tailscale access (`start-tailnet.ps1`).

## TestFlight

Built on a Mac, without EAS. Bundle id and Apple team are set in `.env.local` (`PA_BUNDLE_ID`, `PA_APPLE_TEAM_ID`, see `.env.example`).
You need the app record in App Store Connect. From Git Bash:

```bash
scripts/testflight.sh 1 export   # dry run: archive and sign without uploading
scripts/testflight.sh 1 upload   # upload to TestFlight
```

## Development

```powershell
npm install
npm run typecheck
```

## Voice

- Microphone next to send: dictation. The transcribed text goes into the field and you send it yourself.
- Headphones button (empty field): continuous conversation, you can interrupt by speaking.
- The computer needs `voice_service.py` (port 8091, local only), started by `start-web.ps1` through `start-voice.ps1`.
- The native module is in `modules/voice-io`: it needs a native build, not Expo Go.
