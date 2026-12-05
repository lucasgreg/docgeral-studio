# Security Policy

## Reporting a vulnerability

Please **do not** open a public issue with details of a vulnerability.

Use GitHub's private reporting: **Security › Report a vulnerability** on this repository.
If that option is not available, open an issue saying only that you need a private contact, and the maintainer will reach out.

Include the affected file(s), how to reproduce, and the impact. You will get an acknowledgement as soon as the
maintainer can review it; this is a volunteer-maintained project without a guaranteed response time.

## Scope and design notes

- The studio server listens on `127.0.0.1` only and checks the `Host` header. Exposing it to a network is not supported.
- API keys are stored locally in `dados/chaves.json` and passed to child processes as environment variables.
  They must never be logged, written to project folders or committed.
- `dados/flow_contas/` holds logged-in Chrome profiles (session cookies). Treat that folder like a password store.
- LLM-generated scene components (K90) are filtered before rendering (no network, storage, timers or external URLs)
  and run in a headless browser with a restrictive Content Security Policy. Reports of bypasses are in scope.

## If you leak a key

Removing a key from the current code does **not** remove it from Git history. Revoke/rotate the key at the provider
(Fish Audio, Google AI Studio, DeepSeek, Pexels, Pixabay, DarkPlanner) first, then clean the history.

## Supported versions

Only the latest commit on `main` receives fixes.
