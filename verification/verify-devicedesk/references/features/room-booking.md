# Room booking

## Sub-features

- A Member (or Admin, for themselves) books the Meeting Room (`mr1`, Capacity 8) for 1 to 4 consecutive 30-minute Slots on one Work Day: Meeting Room page → pick **Start** and **End** → **Book these Slots** → confirmation page → **Confirm booking**. The page returns to the timeline with the Slots shown as yours.
- Rules (the Booking public interface, `book_room(actor, room_id, date, SlotRange(first, last), clock)`; `last` is the last Slot held, so 10:00 to 11:30 is Slots 2 to 4): Slots 0 to 17 are 09:00 to 18:00 Asia/Dhaka; at most 4 Slots (2 h); dates from today to today + 14 days; Sunday to Thursday only; the Slot in progress today can be booked, a Slot that has ended cannot. Times are stored in UTC.
- No overlap: not with anyone else's Room Booking in the room, and not with the same Member's own Room Booking anywhere. Back-to-back is allowed. A Member can hold a Desk and a Room Booking on the same day.
- Typed refusals: `too_long` (422), `overlap` (409; carries the Member's own Booking when it is their own clash, shown as a link to My bookings), `slot_ended` (422), `invalid_slots` (422: a time off the half hour, outside 09:00 to 18:00, or an end that isn't after the start), `outside_window` (422), `not_work_day` (422), `unknown_space` (404), `smoke_principal_out_of_scope` (403; the Smoke Principal can't book rooms).
- Cancelling is in [my-bookings.md](my-bookings.md): the Owner can cancel until the Booking ends, and cancelling one that has already started frees all of it.
- State: each Slot is `free`, `mine` or `taken` (with `owner`); the room is `mine` when the viewer holds any Slot (even if every Slot is held), else `taken` when every Slot is held, else `partly_booked` when some are held, else `free`.
- A blocked Meeting Room refuses Bookings with `blocked` (409, "Meeting Room is blocked on ..."): see [blocks.md](blocks.md).

## User path

`/meeting-rooms?date=YYYY-MM-DD` → **Start**, **End**, **Book these Slots** → `/rooms/mr1/book?date=YYYY-MM-DD&start=10:00&end=11:30` (GET: confirmation, or the refusal it would get) → **Confirm booking** (POST `/rooms/mr1/book`, fields `date`, `start`, `end`) → 303 to `/meeting-rooms?date=YYYY-MM-DD`. `end` is when the meeting ends. A refused POST answers the same page with the reason.

## CLI

```bash
uv run python scripts/devicedesk-ctl login --as rahim.khan@example.com
uv run python scripts/devicedesk-ctl goto floor-plan --area meeting-rooms --date 2026-12-02
uv run python scripts/devicedesk-ctl state --date 2026-12-02
uv run python scripts/devicedesk-ctl book room mr1 --date 2026-12-02 --start 10:00 --end 11:30 --dry-run
uv run python scripts/devicedesk-ctl book room mr1 --date 2026-12-02 --start 10:00 --end 11:30
uv run python scripts/devicedesk-ctl state --date 2026-12-02 --diff state-2026-12-02.json
uv run python scripts/devicedesk-ctl screenshot room-after.png --viewport phone
```

- `book room <id> --date --start --end` opens the confirmation page, presses **Confirm booking**, and leaves the timeline open, so a `screenshot` or `snapshot` right after shows the result. Success prints `Booked: Meeting Room on Wed 2 Dec, 10:00–11:30.`
- `--start` and `--end` are `HH:MM` and only apply to rooms. Leaving them out is an error whose `next` is a complete example.
- `--dry-run` asks the confirmation page whether it would be accepted and changes nothing. A refusal is an error in both modes, with the page's message and `next: ... state --date <date>`.
- To see `taken` Slots and `partly_booked`, `login --as` a second email and `state` or `goto` again. The session file holds one identity at a time.
- `goto my-bookings` lists the Room Booking with `where` "Meeting Room" and `when` like "Wed 2 Dec, 10:00–11:30"; `cancel <id>` cancels it whole.

## Selectors

- Booking form: `form.room-form[action="/rooms/mr1/book"]` with `select[name=start]` (options `09:00` to `17:30`) and `select[name=end]` (options `09:30` to `18:00`), hidden `date`.
- Slot: `li.slot[data-slot="10:00"][data-slot-state="free|mine|taken"]` with `aria-label="10:00–10:30, taken by <full name>"`, `.slot-times`, `.slot-state` ("free", "You", "taken") and, for someone else's Slot, `.owner` showing the initials with `data-name` and `title` set to the full name.
- Room: `li.space[data-room-id="mr1"]` with `aria-label="Meeting Room, capacity 8, partly booked"` and `.space-capacity`.
- Confirmation page: `form.confirm-form` with a button "Confirm booking" and `.booking-subject`; a refusal is `p.refusal[data-refusal="overlap"]` plus `a[data-refusal-link]`.

## Gotchas

- The app uses the real clock, so choose dates relative to today in Asia/Dhaka: the next Sunday to Thursday inside 14 days. Today is bookable only from the Slot in progress onward.
- The Start and End menus default to the first free Slot and the one after it, so pressing **Book these Slots** untouched books an hour.
- A refused booking changes nothing: check `state` after one if in doubt.
- The Overview card for the Meeting Room reads "1 of 1 free", "0 of 1 free, 1 partly booked" or "0 of 1 free, you hold a Slot".
