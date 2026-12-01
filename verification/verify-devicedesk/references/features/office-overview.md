# Office Overview

## Sub-features

- A card for the Hall, the Square Room and the Meeting Room, each saying how many Spaces are free on the chosen date ("10 of 10 free"). The Meeting Room card adds ", 1 partly booked" or ", you hold a Slot" when it applies.
- A date picker; dates outside the Booking Window show "Read-only: outside the booking window".
- The Smoke-test Desk is never counted or shown.

## User path

`/` after signing in → click a card → that Area's page or `/meeting-rooms`.

## CLI

```bash
uv run python scripts/devicedesk-ctl goto floor-plan --date 2026-12-01
uv run python scripts/devicedesk-ctl screenshot overview-desktop.png --viewport desktop
uv run python scripts/devicedesk-ctl screenshot overview-phone.png --viewport phone
uv run python scripts/devicedesk-ctl state --date 2026-12-01
```

## Selectors

- `ul.cards > li.card a` with `.card-name` and `.card-free`.
- `form.date-picker`: `input#date[name=date]`, a "Show" button, `.date-text`, `.readonly-note`.

## Gotchas

- Dates read like "Tue 1 Dec" (Asia/Dhaka).
- `goto floor-plan` with no `--area` opens this page.
