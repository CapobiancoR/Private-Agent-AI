# Private Agent: server, clients and remote access

## Two ways to use it
- **Phone only**: an external provider's key saved in the iOS keychain, conversations and memory on the phone. No server. Coding, browser and computer control are not available.
- **With a computer**: the server runs on Windows, Linux or Mac, uses a local model or an external key, and offers chat, memory, voice and Coding to the phone and the desktop app (same interface).

## Model
`providers.py` is the only place that talks to a model, in OpenAI format. Keys are encrypted on the computer (DPAPI on Windows, an owner-only file elsewhere), never go back to the clients, and are valid only for the address they were entered for.

## Remote access
Default: Tailscale only. Cloudflare is optional, chosen from the app (Access and instructions) or from the computer (open-settings.ps1, port 127.0.0.1:8094). Google sign-in is not in the app yet.
Phone -> https -> Cloudflare -> `cloudflared` tunnel (outbound connection only, no open port) -> server on 127.0.0.1.

Cloudflare carries the traffic, but the server decides who gets in. Whoever gets in can run commands on the computer, so all of these defenses are needed:
1. Google sign-in: the server verifies the token's signature, audience and expiry and accepts a single account (`sub`), fixed during installation on the computer itself.
2. Every new device must be approved from the computer. It receives its own revocable token.
3. Coding is also protected by its own key. Away from home it is off until you turn it on.
4. Attempt limits, an access log, no cookies.
5. A dedicated subdomain (for example `agent.example.com`) with a tunnel separate from the website's, so the two services are not mixed.

Remaining risks: Cloudflare sees the traffic in clear; a stolen Google account plus an approved device gives control of the computer; a flaw in the server is reachable from the Internet. Tailscale remains the more closed alternative and keeps working.

## For other users
The domain used for access only serves this installation. Whoever installs the server uses their own Cloudflare domain or Tailscale. A single service for everyone would need a central relay run by us, with its own costs and responsibilities: that is a separate decision.

## Order of work
1. Model configurable for chat, voice and memory (done) and for Coding.
2. Google sign-in and device approval on the server, then the tunnel.
3. Standalone iPhone app.
4. Server that starts on Linux and Mac, desktop app from the same code base.
