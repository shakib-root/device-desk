# Area Floor Plan

## Sub-features

- A plain page per Area listing every Desk from the Layout data: the Hall (`a1-d1`…`a1-d10`) and the Square Room (`a2-d1`…`a2-d7`).
- Each Desk shows its State for the chosen date (every Desk is free until booking arrives).
- Unknown Areas answer 404. The isometric drawing is not built yet.

## User path

`/` → the Area's card → `/areas/hall` or `/areas/square-room`, optionally `?date=YYYY-MM-DD`.

## CLI

```bash
uv run python scripts/devicedesk-ctl goto floor-plan --area hall
uv run python scripts/devicedesk-ctl snapshot
uv run python scripts/devicedesk-ctl screenshot hall-desktop.png --viewport desktop
uv run python scripts/devicedesk-ctl screenshot hall-phone.png --viewport phone
```

## Selectors

- Each Desk: `li.space[data-desk-id="a1-d3"]` with `aria-label="Hall, Desk 3, free"`, classes `space-free|mine|taken|blocked`, children `.space-label` and `.space-state`.
- Heading `h1` is the Area name.

## Gotchas

- `snapshot` shows each Desk as `listitem "Hall, Desk 3, free"`: assert on that rather than on CSS classes.
- The Smoke-test Desk (`smoke-d1`) must never appear anywhere on the page.
