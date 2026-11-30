# Floor Plan (web)

Server-rendered pages. There are no sketch drawings yet: Spaces are an accessible list.

## Sub-features

- Office Overview `/`: a card per Area and the Meeting Room, each with how many Spaces are free.
- Area page `/areas/<area-id>` (`hall`, `square-room`): a list of Desks with their state.
- Meeting Rooms `/meeting-rooms`: the list plus a timeline of Slots.
- Date picker on every page: `?date=YYYY-MM-DD`; dates outside the Booking Window show a read-only note.
- `GET /api/version` returns `{"sha": ...}`: the git SHA the app was started with.

## User path

Sign in, open the Office Overview, pick a card, change the date.

## CLI commands

```bash
uv run python scripts/devicedesk-ctl login --as member
uv run python scripts/devicedesk-ctl goto floor-plan                          # Office Overview
uv run python scripts/devicedesk-ctl goto floor-plan --area hall --date 2026-12-06
uv run python scripts/devicedesk-ctl goto floor-plan --area meeting-rooms
uv run python scripts/devicedesk-ctl screenshot hall-desktop.png --viewport desktop
uv run python scripts/devicedesk-ctl screenshot hall-phone.png --viewport phone
uv run python scripts/devicedesk-ctl snapshot                                 # accessibility tree
```

## Selectors

- Space: `[data-desk-id]`, `[data-room-id]`, with an `aria-label` such as "Hall, Desk 3, free" or "Meeting Room, capacity 8, free".
- Cards: `.cards .card a`; date picker `#date`, `.date-text`, `.readonly-note`.
- Timeline: `.timeline .slot`, with `.slot-times` and `.slot-state`.
- Header: `nav[aria-label="Places"]`.

## Gotchas

- Tap targets must be at least 44 by 44 and nothing may scroll sideways on a phone (`scripts/capture_evidence.py` checks it).
- `my-bookings` and `admin` don't exist yet: `goto` reports 404.
