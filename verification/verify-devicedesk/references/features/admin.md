# Admin: cancel any Booking and the admin view

## Sub-features

- **Admin view** (`/admin?date=YYYY-MM-DD`, default today in Asia/Dhaka) lists every Space for the date, grouped as Hall, Square Room and Meeting Room, each with its Owner and Booking times ("all day" for a Desk, "10:00–11:00" for a Room Booking, several holds for a busy room, earliest first). Free Spaces say "Free". The Smoke-test Desk is never listed. Any date works, including past dates and dates beyond the Booking Window. Booking public interface: `holds_on`.
- **Admins only.** A Member gets HTTP 403 with `p.refusal[data-refusal="not_admin"]` and no Space list. A signed-out visitor is sent to sign-in. The header's "Admin" link shows for Admins only.
- **Admin cancel.** An Admin cancels any Member's active Booking until it ends, through the same cancel page as My bookings (`/bookings/<id>/cancel`). The cancel page adds "This is someone else's Booking. They will see it marked "cancelled by admin"". Confirming redirects to `/admin?date=<the Booking's date>`. The Booking records `cancelled_by = admin`, and its Owner sees "Cancelled by admin" on My bookings. An Admin cancelling their own Booking records `owner` ("Cancelled by you") and returns to My bookings.
- Refusals are the same as for Owners: `unknown_booking` (404), `already_cancelled` (409), `booking_ended` (409). A Member cancelling someone else's Booking still gets `not_owner` (403). The Admin can't cancel a Smoke Principal Booking (`not_owner`); it isn't shown in the admin view either.
- **No booking for someone else.** The admin view has no booking control, and no page takes an owner. A request to book a Desk or the Meeting Room (GET confirm page or POST) carrying `owner`, `owner_id`, `member`, `member_id`, `for` or `on_behalf_of` is refused with HTTP 403 `data-refusal="booking_for_someone_else"` and books nothing. A Booking is always made for the signed-in actor.
- The admin page also lists active Blocks with a Lift button and a form to preview a new one: see [blocks.md](blocks.md). `goto admin` returns them as `blocks`.

## User path

Sign in as an Admin → header **Admin** → pick a date → **Cancel** beside a hold → `/bookings/<id>/cancel` → **Confirm cancellation** → back on `/admin?date=...` without that hold.

## CLI

```bash
uv run python scripts/devicedesk-ctl login --as rahim.khan@example.com
uv run python scripts/devicedesk-ctl book desk a1-d3 --date 2026-12-02
uv run python scripts/devicedesk-ctl login --as admin
uv run python scripts/devicedesk-ctl goto admin --date 2026-12-02
uv run python scripts/devicedesk-ctl screenshot admin-view-desktop.png --viewport desktop
uv run python scripts/devicedesk-ctl cancel 1
uv run python scripts/devicedesk-ctl login --as rahim.khan@example.com
uv run python scripts/devicedesk-ctl goto my-bookings
uv run python scripts/devicedesk-ctl screenshot my-bookings-after-admin-cancel-phone.png --viewport phone
```

- `goto admin` returns a `holds` list: `booking_id`, `space`, `owner`, `times`, `can_cancel`. That is where an Admin finds the id for `cancel`.
- `goto admin` as a Member is an error: "Only Admins can open admin ..." with `next: ... login --as admin`.
- `cancel <id>` as an Admin of someone else's Booking leaves the admin page open and reports `status: "Cancelled by admin"`. `--dry-run` works as in [my-bookings.md](my-bookings.md).
- `login --as admin` signs in as the configured development Admin (`admin@devicedesk.test`); any other email is a Member.

## Selectors

- Space card: `li[data-admin-space="<space id>"]` with `aria-label` like "Hall, Desk 3, free" or "Hall, Desk 3, held by rahim.khan, all day".
- Hold: `[data-hold-booking-id][data-space-id][data-owner]` with `.hold-owner` (title is the Owner's email), `.hold-times` and `a.cancel-link[data-cancel-link]` (absent once the Booking has ended).
- Headings: "Admin: who holds what" and one `h2` per section.
- Member refusal: `p.refusal[data-refusal="not_admin"]`. Booking-for-others refusal: `p.refusal[data-refusal="booking_for_someone_else"]`.
- Cancel page note for others' Bookings: `p[data-admin-cancel]`.

## Gotchas

- Test-login names are the email's local part, so Owners show as `rahim.khan`.
- The admin view shows only active Bookings; a cancelled one disappears from it and appears in its Owner's My bookings.
- Booking ids are per database: read them from `goto admin`.
