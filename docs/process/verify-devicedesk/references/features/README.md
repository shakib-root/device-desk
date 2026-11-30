# Feature Map

One file per feature that exists. Add a file when a ticket adds a feature, and update the file when a ticket changes one. Each file has the same sections: Sub-features, User path, CLI commands, Selectors, Gotchas.

| Feature | File | Code |
|---|---|---|
| Identity | [identity.md](identity.md) | `src/devicedesk/identity/` |
| Layout | [layout.md](layout.md) | `src/devicedesk/layout/` |
| Booking (State read model only so far) | [booking.md](booking.md) | `src/devicedesk/booking/` |
| Floor Plan (web) | [floor-plan.md](floor-plan.md) | `src/devicedesk/web/` |
| devicedesk-ctl | [devicedesk-ctl.md](devicedesk-ctl.md) | `scripts/devicedesk_ctl/` |

Not built yet, so no file: Ops (`/healthz`, `/readyz`, `/metrics`), Entra sign-in, booking, cancelling, Blocks, My bookings, admin, release gate.
