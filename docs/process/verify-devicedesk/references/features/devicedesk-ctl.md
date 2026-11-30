# devicedesk-ctl

The verification CLI itself: `scripts/devicedesk-ctl`, code in `scripts/devicedesk_ctl/`, tests in `tests/test_ctl.py`.

## Sub-features

- Contract: JSON by default, `--human`, `--dry-run` on every writing command, `--help` on every subcommand, every error has `error` and `next`.
- Evidence: `state`, `state --diff` and `screenshot` write into `.evidence/` and `.evidence/manifest.json`.
- Local app lifecycle: `serve`, `reset`, `seed`, `cleanup`, `server-log` (only for the app `serve` started).
- `doctor`: app reachable, app's git SHA, test login on, Chromium launches (names missing system libraries).

## User path

See `SKILL.md` in the verify-devicedesk skill.

## CLI commands

```bash
uv run python scripts/devicedesk-ctl doctor
uv run python scripts/devicedesk-ctl <command> --help
uv run python scripts/devicedesk-ctl <writing command> --dry-run
```

Global options on every command: `--human`, `--url`, `--home` (default `.ctl/`), `--evidence` (default `.evidence/`). Environment: `DEVICEDESK_URL`, `DEVICEDESK_CTL_HOME`, `DEVICEDESK_EVIDENCE`.

## Selectors

None. It is the tool that uses the other features' selectors.

## Gotchas

- Each command opens its own browser. The signed-in session, current page and console/network logs persist in `.ctl/`.
- `state` talks to the JSON endpoint; it never imports app code.
- `seed --scenario` knows only `empty` for now; unknown names list the known ones.
