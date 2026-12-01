# Meeting Room page

## Sub-features

- The Meeting Room (`mr1`, Capacity 8) as a Space, with its accessible name "Meeting Room, capacity 8, free".
- A timeline of the 18 Slots from 09:00 to 18:00, each with its State and, for someone else's Slot, the holder's initials (full name on hover, focus or tap). The room's Capacity is shown above it.
- States: the room is `free`, `partly_booked`, `taken` (every Slot held by others) or `mine` (the viewer holds any Slot). Booking rules and the booking form are in [room-booking.md](room-booking.md).
- Dates outside the Booking Window, and Fridays and Saturdays, show the timeline without the booking form.

## User path

`/` → the Meeting Room card → `/meeting-rooms`, optionally `?date=YYYY-MM-DD`.

## CLI

```bash
uv run python scripts/devicedesk-ctl goto floor-plan --area meeting-rooms --date 2026-12-01
uv run python scripts/devicedesk-ctl snapshot
uv run python scripts/devicedesk-ctl screenshot room-desktop.png --viewport desktop
uv run python scripts/devicedesk-ctl screenshot room-phone.png --viewport phone
```

## Selectors

- Room: `li.space[data-room-id="mr1"]`, with `.space-capacity` ("Capacity 8").
- Timeline: `section.timeline` containing `ol.slots > li.slot[data-slot][data-slot-state]` with `.slot-times` ("09:00–09:30"), `.slot-state` and, when taken, `.owner`.
- Booking form: `form.room-form` (see [room-booking.md](room-booking.md)).

## Gotchas

- The name appears once in the body: the heading says "Timeline" when there is one room.
- `state` returns the Slots too: `spaces[-1].slots` has 18 entries, each with `start`, `end`, `state` and `owner`.
