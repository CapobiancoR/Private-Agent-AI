# Contributing to Private Agent

Thanks for helping. Translations, Linux and macOS support, tests and docs are especially welcome.

## Setup

```bash
git clone https://github.com/CapobiancoR/Private-Agent-AI.git
cd Private-Agent-AI
pip install -r requirements-web.txt ruff pre-commit
pre-commit install
cp .env.example .env.local                      # your own values, never committed
cd ios-client && cp .env.example .env.local && npm ci
```

## Branches and commits

- Branch from `main`, named `type/short-description` in lowercase, with type one of
  `feat`, `fix`, `docs`, `chore`, `refactor`, `test`, `ci`, `perf`. Example: `feat/android-app`.
- Use [Conventional Commits](https://www.conventionalcommits.org) for commit messages and PR titles:
  `fix(coding): ask before leaving the project folder`.
- Keep pull requests focused. One topic per PR.

## Before you open a PR

```bash
python -m ruff check .
python -m ruff format --check .
python -m unittest discover tests
cd ios-client && npm run typecheck
```

CI runs the same checks, plus a secret scan (gitleaks) and a branch-name check.

## Never commit

Keys, tokens, `.env.local`, personal hostnames or IP addresses, Apple team IDs, chat or memory data. If you think you committed one, tell us right away (see [SECURITY.md](SECURITY.md)) and rotate it.

## Code style

Python is formatted and linted with ruff (config in `pyproject.toml`). Keep changes small and readable, and add a test when you fix a bug. New user-facing text should be translatable.

## License

By contributing you agree that your work is released under the [MIT license](LICENSE).
