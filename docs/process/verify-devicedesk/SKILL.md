---
name: verify-devicedesk
description: Verify a DeviceDesk change by driving the running app through devicedesk-ctl and collecting Evidence. Use whenever you change a feature, review a pull request, run a Persona, or need to see the app working.
---

# Verify DeviceDesk

Drive the app only through `devicedesk-ctl`, never by importing app code. It signs in, navigates, reads State, takes screenshots, and writes everything it captures into `.evidence/` with `.evidence/manifest.json` (see `docs/process/evidence.md`).

```bash
uv run python scripts/devicedesk-ctl <command> [options]
```

Every command prints JSON. Add `--human` to read it yourself. Every error carries a `next` field: the command to run to recover. `--help` works on every subcommand, `--dry-run` on every command that writes.

## Verify a change

1. `serve` starts the app from this checkout, with test login on and a fresh database in `.ctl/`. It reports the URL and the SHA.
2. `doctor` confirms the app answers, reports its git SHA (`app_matches_checkout` says whether it is this checkout), and launches Chromium. If Chromium can't start, `doctor` names the missing system libraries and the `sudo apt-get install ...` a human must run. Agents can't install system packages: stop and say so in your final message.
3. `seed --scenario empty` (or `reset`) gives a known starting state.
4. `login --as member` (or `admin`, or an email address) signs in.
5. `goto floor-plan --area hall --date 2026-12-06`, then act and look. `state --date ...` returns every Space's State as JSON, the cheapest thing to assert on.
6. Capture Evidence: `screenshot hall-desktop.png --viewport desktop`, `screenshot hall-phone.png --viewport phone`, and `state --note "..."`. To show a change, take a `state` before, act, then `state --diff <the earlier file>`: that writes a `state-diff`.
7. `cleanup` stops the app and removes `.ctl/`. `.evidence/` stays.

## Commands

| Group | Command | Writes |
|---|---|---|
| Setup | `doctor`, `serve [--port] [--sha]`, `seed --scenario <name>`, `reset`, `login --as <member\|admin\|email>` | `serve`, `seed`, `reset`, `login` |
| Navigate | `goto <floor-plan\|my-bookings\|admin> [--area] [--date]`, `wait-settle` | `goto` |
| Inspect | `state [--date] [--note] [--diff]`, `snapshot`, `screenshot <path> --viewport desktop\|phone [--note]` | `state`, `screenshot` |
| Logs | `console`, `network-log`, `server-log --tail N` | none |
| Tidy | `cleanup` | `cleanup` |

Pages that don't exist yet (`my-bookings`, `admin`) make `goto` fail with their status and a next command.

`screenshot` photographs the page `goto` last opened, at the size you ask for. Paths are inside `.evidence/`. Photographing the same path again replaces its manifest entry.

`console`, `network-log` and `server-log` read what earlier commands recorded: the browser's console and requests, and the output of the app that `serve` started. An app you started yourself has no server log here.

## Gotchas

- Test login exists only in development. Production refuses to start with it on, and `login` against a server without it fails with `next: serve`.
- `reset` and `seed` restart the app that `serve` started (deleting its database). They can't touch an app you launched yourself.
- Dates outside today to today + 14 days are read-only.
- The Smoke-test Desk (`smoke-d1`) never appears in State or on a page.
- The `.ctl/` session holds the signed-in browser cookies. `login` replaces it.

## Feature Map

One file per feature: sub-features, user path, CLI commands, selectors, gotchas. Start at [references/features/README.md](references/features/README.md). A pull request that changes a feature updates its file.
