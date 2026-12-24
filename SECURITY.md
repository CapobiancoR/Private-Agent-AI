# Security Policy

Private Agent can run commands and drive a browser on the computer where it is installed, so security reports are taken seriously.

## Reporting a vulnerability

**Please do not open a public issue.** Use GitHub's private reporting instead:
**Security → Report a vulnerability** on this repository.

Include what you found, how to reproduce it, and the impact you expect. You will get a first answer within 7 days. We will agree on a fix and a disclosure date with you, and credit you if you wish.

## Supported versions

Only the latest release on `main` receives security fixes.

## Scope

In scope: the server (bridge, Coding API, browser proxy, login vault), the approval policy, authentication and device approval, and the clients.

Known and documented limits (see the README, *Privacy and security*) are not vulnerabilities by themselves, for example that an approved shell command runs as the local user.

## Hardening tips for users

- Keep the server on a Tailscale tailnet; do not expose the raw model API.
- Prefer *Manual* or *Auto* approval mode over *No confirmations*.
- Never commit `.env.local`, `chat-state/`, `coding-state/` or any key file. The repository's CI runs gitleaks to catch accidents.
