# Booking

Only the State read model exists so far: every Space is free. Booking, cancelling and Blocks arrive in later tickets, and each updates this file.

## Sub-features

- State of every Space for a date (`GET /api/state[?date=YYYY-MM-DD]`), signed in only.
- Booking Window: today to today + 14 days (Asia/Dhaka). Other dates have `"readonly": true`.
- Meeting Room Slots: 09:00 to 18:00, 30 minutes each (18 Slots).

## User path

Open a Floor Plan for a date and read each Space's state text.

## CLI commands

```bash
uv run python scripts/devicedesk-ctl login --as member
uv run python scripts/devicedesk-ctl state --date 2026-12-06 --note "every Space free"
uv run python scripts/devicedesk-ctl state --diff state.json    # a state-diff against an earlier state
```

`state` returns `{"date", "readonly", "spaces": [...]}`: desks carry `id, kind, area, label, state, owner`; rooms carry `id, kind, label, capacity, state, slots`. States: `free | mine | taken | partly_booked | blocked`.

## Selectors

None: assert on `state`, not on the page.

## Gotchas

- `state` is 401 when signed out; the CLI's next command is `login --as member`.
- Smoke Principal calls are refused (`smoke_principal_out_of_scope`).
