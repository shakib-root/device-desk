# Desk booking

## Sub-features

- A Member (or Admin, for themselves) books one Desk for one Work Day: Area page → **Book** on a free Desk → confirmation page → **Confirm booking**. The page returns to the Area page with the Desk shown as mine.
- Rules (the Booking public interface, `book_desk`): one active Desk Booking per Desk per date and one per Member per date (also partial unique indexes in SQLite); dates from today to today + 14 days in Asia/Dhaka, inclusive; Sunday to Thursday only; today is bookable at any time of day.
- Typed refusals: `outside_window`, `not_work_day`, `desk_taken`, `already_booked_that_day` (carries the existing Booking, shown as a link to its Area page for that date), `unknown_space`, `smoke_principal_out_of_scope`.
- Only the Smoke Principal can book the Smoke-test Desk (`smoke-d1`). A Member asking for it gets `unknown_space` (404 on the web). The Smoke Principal has no web route yet.
- State: `free`, `mine` (the viewer holds it), `taken` (someone else, with `owner.initials` and `owner.name`). Dates outside the window render read-only with no Book control; Fridays and Saturdays show "Not a Work Day" and no Book control.
- Cancelling and My bookings are in [my-bookings.md](my-bookings.md): a cancelled Desk is `free` again on the next State read and can be booked straight away.
- A blocked Desk shows `blocked` with no Book link, and booking it is refused with `blocked` (409, "... is blocked on ..."): see [blocks.md](blocks.md).

## User path

`/areas/hall?date=YYYY-MM-DD` → **Book** on a free Desk → `/desks/a1-d3/book?date=YYYY-MM-DD` (GET: confirmation, or the refusal with the reason it would get) → **Confirm booking** (POST `/desks/a1-d3/book`, form field `date`) → 303 to `/areas/hall?date=YYYY-MM-DD`. A refused POST answers the same page with the reason: 409 `desk_taken` / `already_booked_that_day`, 422 `outside_window` / `not_work_day`, 404 unknown Desk.

## CLI

```bash
uv run python scripts/devicedesk-ctl login --as rahim.khan@example.com
uv run python scripts/devicedesk-ctl goto floor-plan --area hall --date 2026-12-02
uv run python scripts/devicedesk-ctl state --date 2026-12-02
uv run python scripts/devicedesk-ctl book desk a1-d3 --date 2026-12-02 --dry-run
uv run python scripts/devicedesk-ctl book desk a1-d3 --date 2026-12-02
uv run python scripts/devicedesk-ctl state --date 2026-12-02 --diff state-2026-12-02.json
uv run python scripts/devicedesk-ctl screenshot hall-after.png --viewport phone
```

- `book desk <id> --date` opens the confirmation page, presses **Confirm booking**, and leaves the Area page open, so a `screenshot` or `snapshot` right after shows the result. Success prints `Booked: Hall, Desk 3, mine on <date>.`
- `--dry-run` asks the confirmation page whether it would be accepted and changes nothing. A refusal is an error in both modes, with the page's message and `next: ... state --date <date>` (`state` for a bad date or Desk).
- To see "taken", `login --as` a second email (the session file holds one identity at a time) and `state` or `goto` again. Test-login names are the part of the email before `@`, so `rahim.khan@example.com` is `rahim.khan` with initials `RA`; real Entra names give initials like `RK`.

## Selectors

- Free Desk: `li.space.space-free[data-desk-id="a1-d3"]` with `aria-label="Hall, Desk 3, free"` and a child `a.book-link` (href `/desks/a1-d3/book?date=...`).
- Mine: `space-mine`, `aria-label="Hall, Desk 3, mine"`, visible text "You", no Book link.
- Taken: `space-taken`, `aria-label="Hall, Desk 3, taken by <full name>"`, child `.owner` showing the initials with `data-name` and `title` set to the full name (hover or tap/focus shows it).
- Confirmation page: `form.confirm-form` with a button "Confirm booking"; a refusal is `p.refusal[data-refusal="desk_taken"]` plus `a[data-refusal-link]`.

## Gotchas

- The app uses the real clock, so choose dates relative to today in Asia/Dhaka: the next Sunday to Thursday inside 14 days. Friday and Saturday are refused as `not_work_day`; the 15th day ahead is `outside_window`.
- Other free Desks still show Book after you hold a Desk that day. Pressing it is refused with a link to your existing Booking.
- `state` for the Smoke Principal's booking never shows it: `smoke-d1` is in no State.
- Concurrency is settled by a SQLite write lock taken before the check, with the unique indexes as a backstop.
