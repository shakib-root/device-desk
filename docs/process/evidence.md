# Evidence

Every pull request carries Evidence that the change works, captured from the running app. The `evidence` check fails a pull request without it. Docs-only changes are exempt: every changed file is Markdown, or sits under `docs/`, `.claude/`, `verification/`, `gallery/` or `feedback/`.

## Capture

Capture Evidence into `.evidence/` (gitignored) at the repo root, and list every file in `.evidence/manifest.json`:

```json
{
  "items": [
    {"kind": "screenshot", "path": "floor-plan-desktop.png", "viewport": "desktop", "note": "Hall, a1-d3 mine"},
    {"kind": "screenshot", "path": "floor-plan-phone.png", "viewport": "phone", "note": "Hall, a1-d3 mine"},
    {"kind": "state-diff", "path": "state-diff.json", "viewport": null, "note": "a1-d3 free to mine"}
  ]
}
```

- `kind` is one of `screenshot`, `state`, `state-diff`, `trace` or `log`.
- `path` is relative to `.evidence/`.
- `viewport` is `desktop` or `phone` for screenshots, otherwise `null`.

From ticket 01b on, `devicedesk-ctl` writes these files and the manifest entries itself. Before that (ticket 01a only), a short Playwright script writes them.

## What a pull request needs

- **UI changes** (templates, static files, drawings, the Layout data): at least one `desktop` and one `phone` screenshot of what changed, plus a `state` or `state-diff` where the State changes.
- **Other code changes:** at least one item that shows the behaviour: a `state-diff`, `state`, a `trace`, or a `log` excerpt for infrastructure work such as deploys.

## Where it goes

You don't publish anything yourself. After the implement session, the driver:

1. publishes `.evidence/` to the `evidence` branch under `sha/<head-sha>/`;
2. embeds the screenshots and links the rest in the pull request description.

The `evidence` check then reads `sha/<head-sha>/manifest.json` from the `evidence` branch. The check's code always comes from `main`, never from the pull request.

The `evidence` branch also holds the daily galleries (`gallery/<date>.html`), the published run status, persona and real-feedback results, and the Release Gate's Baselines (`release-baselines/<sha>.json`). GitHub Pages serves it at https://shakib-root.github.io/device-desk/.
