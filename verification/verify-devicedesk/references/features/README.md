# Feature Map

One file per feature that exists. Each lists sub-features, the user path, the `devicedesk-ctl` commands that verify it, selectors, and gotchas. Change a feature, update its file.

| Feature | File | Code |
|---|---|---|
| Sign in (test login) | [sign-in.md](sign-in.md) | `identity`, `web/_session.py`, `web/_settings.py` |
| Office Overview | [office-overview.md](office-overview.md) | `web`, `layout`, `booking` |
| Area Floor Plan | [area-floor-plan.md](area-floor-plan.md) | `web`, `layout`, `booking` |
| Meeting Room page | [meeting-room.md](meeting-room.md) | `web`, `layout`, `booking` |
| State endpoint | [state-endpoint.md](state-endpoint.md) | `booking`, `web/_app.py` |
| Desk booking | [desk-booking.md](desk-booking.md) | `booking`, `web/_desk_routes.py`, `scripts/devicedesk_ctl` |
| Room booking | [room-booking.md](room-booking.md) | `booking`, `web/_room_routes.py`, `scripts/devicedesk_ctl` |
| My bookings and cancelling | [my-bookings.md](my-bookings.md) | `booking`, `web/_booking_routes.py`, `scripts/devicedesk_ctl` |
| Admin view and admin cancel | [admin.md](admin.md) | `booking`, `web/_admin_routes.py`, `web/_own_bookings.py`, `scripts/devicedesk_ctl` |
| Blocks | [blocks.md](blocks.md) | `booking/_blocks.py`, `web/_block_routes.py`, `web/_block_views.py`, `scripts/devicedesk_ctl` |

The `ops` package is empty.
