# My bookings and cancelling

## Sub-features

- **My bookings** (`/my-bookings`) lists the signed-in Member's Bookings: "Upcoming" first (soonest first), then "Past and cancelled" (newest first). A Desk Booking reads like "Hall, Desk 3" and "Wed 2 Dec, all day" (Asia/Dhaka). A Room Booking reads like "Meeting Room" and "Sun 29 Nov, 10:00–11:30" and sorts among Desk Bookings by its start. Statuses: Upcoming, Past, "Cancelled by you" or "Cancelled by admin" (see [admin.md](admin.md)).
- **Cancelling** (Booking public interface: `check_cancellation`, `cancel`, `list_bookings`). The Owner can cancel until the Booking ends. A Desk Booking ends at midnight at the end of its Dhaka date, so today's Desk can be cancelled all day. A Room Booking ends at its last Slot's end; one that has already started can still be cancelled, and cancelling it frees all of it (the cancel page says so: "This Booking has already started"). Everyone else gets `not_owner`, except an Admin, who can cancel any Member's Booking ([admin.md](admin.md)). Past Bookings have no Cancel control.
- A cancelled Booking stays in history. Its Desk is free on the next State read for everyone, and anyone can book it straight away.
- Typed refusals: `not_owner` (403), `unknown_booking` (404), `already_cancelled` (409), `booking_ended` (409), `smoke_principal_out_of_scope` (403; the Smoke Principal can cancel only its own Smoke-test Desk Booking and can't list Bookings).
- Room Bookings are made as in [room-booking.md](room-booking.md); every rule here applies to them too.

## User path

`/my-bookings` → **Cancel** on an upcoming Booking → `/bookings/<id>/cancel` (GET: names the Desk and the day, or shows the refusal) → **Confirm cancellation** (POST `/bookings/<id>/cancel`) → 303 to `/my-bookings`, where the Booking is under "Past and cancelled" as "Cancelled by you". **Keep it** returns without cancelling.

## CLI

```bash
uv run python scripts/devicedesk-ctl login --as rahim.khan@example.com
uv run python scripts/devicedesk-ctl book desk a1-d3 --date 2026-12-03
uv run python scripts/devicedesk-ctl state --date 2026-12-03 --note "before cancel"
uv run python scripts/devicedesk-ctl goto my-bookings
uv run python scripts/devicedesk-ctl cancel 2 --dry-run
uv run python scripts/devicedesk-ctl cancel 2
uv run python scripts/devicedesk-ctl state --date 2026-12-03 --diff state-2026-12-03.json
uv run python scripts/devicedesk-ctl screenshot my-bookings-after.png --viewport phone
```

- `goto my-bookings` returns a `bookings` list: `id`, `date`, `where`, `when`, `status` (`upcoming`, `past`, `cancelled`), `status_text` and `can_cancel`. That is where an agent finds the id for `cancel`.
- `cancel <id>` opens the cancel page, presses **Confirm cancellation** and leaves My bookings open for a `screenshot` or `snapshot`. Success prints `Cancelled Booking <id>: Hall, Desk 3 on Thu 3 Dec.` and the new `status`.
- `--dry-run` asks the cancel page whether it would be accepted and changes nothing. A refusal is an error in both modes, with the page's message and `next: ... goto my-bookings`.
- The session file holds one identity at a time: `login --as` another email to see someone else's view, or to check `not_owner`.

## Selectors

- Booking row: `li.booking[data-booking-id][data-booking-status="upcoming|past|cancelled"][data-date]` with children `.booking-where`, `.booking-when`, `.booking-status`.
- Cancel control: `a.cancel-link[data-cancel-link]` (href `/bookings/<id>/cancel`, `aria-label="Cancel Hall, Desk 3, Wed 2 Dec, all day"`). Only upcoming rows have it.
- Cancel page: `.booking-subject`, a form with the button "Confirm cancellation"; a refusal is `p.refusal[data-refusal="not_owner"]` plus `a[data-refusal-link]` back to My bookings.
- Headings: "Upcoming" and "Past and cancelled". An empty list says "You have no Bookings yet".
- The header's "My bookings" link is on every signed-in page.

## Gotchas

- Booking ids are per database, so read them from `goto my-bookings` instead of guessing.
- A Booking made for today is "Upcoming" until Asia/Dhaka midnight, not until 18:00.
- A refused cancel changes nothing: check `state` or `goto my-bookings` after one if in doubt.
