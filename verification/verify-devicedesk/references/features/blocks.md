# Blocks for a Space or the whole Office

## Sub-features

- **Block scope.** An Admin Blocks one Desk, the Meeting Room, or the whole Office (`scope = office`) for a range of dates, both ends included. The start date can't be in the past (today in Asia/Dhaka is fine); the end can't be before the start. There is no upper limit on the range. The Smoke-test Desk can't be Blocked on its own (`unknown_space`) and Office Blocks never cover it. Booking public interface: `preview_block`, `create_block`, `lift_block`, `active_blocks`.
- **Preview, then confirm.** `GET /admin/blocks/new?scope=<id|office>&from=YYYY-MM-DD&to=YYYY-MM-DD` lists the active Bookings the Block would cancel (Owner, Space, date and times) and changes nothing. **Confirm Block** posts `POST /admin/blocks` (fields `scope`, `from`, `to`) and redirects to `/admin?date=<from>`.
- **What a Block does.** Creating it cancels, in the same transaction, every active Booking inside it that hasn't ended, marked `cancelled by admin` (its Owner sees "Cancelled by admin" on My bookings). A room Booking earlier today that has already ended stays in history. Lifting a Block never restores cancelled Bookings.
- **Blocked Spaces.** State `blocked` in `/api/state` and on the Floor Plan (red hatching, no Book link). A blocked Meeting Room has every Slot `blocked` and no booking form. Booking a blocked Space is refused with `blocked` (HTTP 409) whatever the date.
- **Lift.** The admin page lists active Blocks (not lifted, not yet ended) with a **Lift** button each (`POST /admin/blocks/<id>/lift`, redirect to `/admin`). Lifting twice is `already_lifted` (409), an unknown id `unknown_block` (404).
- **Admins only.** A Member gets HTTP 403 `data-refusal="not_admin"` from every Block page and action; signed out goes to sign-in.
- Refusals for a bad Block: `invalid_range` (422), `block_starts_in_the_past` (422), `unknown_space` (404).

## User path

Sign in as an Admin → **Admin** → under **Blocks** pick the Space (or "The whole Office"), From and To → **Preview Block** → read who is affected → **Confirm Block** → the Block appears in the list; the Floor Plan for those dates shows the Space blocked. **Lift** removes it.

## CLI

```bash
uv run python scripts/devicedesk-ctl login --as admin
uv run python scripts/devicedesk-ctl block desk a1-d3 --from 2026-12-02 --to 2026-12-03 --dry-run
uv run python scripts/devicedesk-ctl block desk a1-d3 --from 2026-12-02 --to 2026-12-03
uv run python scripts/devicedesk-ctl block room mr1 --from 2026-12-02 --to 2026-12-02
uv run python scripts/devicedesk-ctl block office --from 2026-12-06 --to 2026-12-08
uv run python scripts/devicedesk-ctl goto admin
uv run python scripts/devicedesk-ctl lift 1
```

- `block <desk|room|office> [<id>] --from --to`: office takes no id. `--dry-run` opens the preview only and returns `cancels`, a list of "Booking 4: rahim.khan Hall, Desk 3 Wed 2 Dec, all day". The real run presses Confirm Block, reports `cancelled` (the same list), `block` (the new id) and leaves `/admin` open for a screenshot.
- `lift <block-id>` presses Lift (`--dry-run` only checks the Block is listed). The id comes from `goto admin`, which returns a `blocks` list: `id`, `scope`, `kind`, `from`, `to`, `what`, `when`.
- Errors name the next command: a Member gets `login --as admin`; an unknown Space `state`; a bad range or past start the `block` example; a kind that doesn't match the id ("'a1-d3' is a desk, not a room") the right `block` form.
- Evidence flow: `state --date D` → `block ... --dry-run` (the preview) → `block ...` → `screenshot` of `/admin` → `goto floor-plan --area hall --date D` → `screenshot` desktop and phone → `state --date D --diff <earlier.json>`.

## Selectors

- Admin page: `section[data-blocks]`; each active Block `li[data-block-id][data-block-scope][data-block-kind][data-from][data-to]` with `.block-scope`, `.block-range` and a `button` labelled "Lift the Block on <where>, <when>"; empty list `p[data-no-blocks]`.
- Form: `form.block-form` (`select#block-scope`, `input#block-from`, `input#block-to`, button "Preview Block").
- Preview: `.booking-subject[data-block-scope][data-block-kind]`, `p[data-block-count]`, `li[data-affected-booking-id]`, button "Confirm Block".
- Refusals: `p.refusal[data-refusal="blocked|not_admin|invalid_range|block_starts_in_the_past|unknown_space|unknown_block|already_lifted"]`.
- Floor Plan: `li.space-blocked` with `aria-label` like "Hall, Desk 3, blocked"; Meeting Room `li.slot-blocked`.

## Gotchas

- Preview and confirm are separate requests: Bookings made between them are cancelled too, and the confirmed count can differ from the preview.
- Block dates are local dates (Asia/Dhaka). A Block over a Friday or Saturday is allowed.
- A lifted or ended Block disappears from the admin list; the Bookings it cancelled stay cancelled in My bookings.
- The Floor Plan is still a list of Spaces; the hatched drawing comes with the Floor Plan art.
