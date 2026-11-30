# Layout

## Sub-features

- Layout data in `src/devicedesk/layout/layout.yaml`: Areas (Hall `a1`, Square Room `a2`), Desks `a1-d1`..`a1-d10` and `a2-d1`..`a2-d7`, the Meeting Room `mr1` (Capacity 8), and the hidden Smoke-test Desk `smoke-d1`.
- Validated at startup; the app refuses to start on an invalid Layout.
- `DEVICEDESK_LAYOUT` points the app at another Layout file.

## User path

Nothing to click: the Layout decides which Spaces every page and `state` list. Check it through the Floor Plan.

## CLI commands

```bash
uv run python scripts/devicedesk-ctl state          # 17 desks and mr1, no smoke-d1
```

## Selectors

Spaces on pages are `[data-desk-id="a1-d3"]` and `[data-room-id="mr1"]`, with an `aria-label` like "Hall, Desk 3, free".

## Gotchas

- The Smoke-test Desk is in no drawing and never listed.
- Labels are data: "Hall", "Square Room", "Meeting Room" are placeholders.
