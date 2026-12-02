# State endpoint

## Sub-features

- `GET /api/state?date=YYYY-MM-DD` returns the State of every Space for a date (default today in Asia/Dhaka), computed for the signed-in actor.
- `GET /api/version` returns `{"git_sha": ...}` from the `GIT_SHA` setting, with no sign-in. `doctor` reads it.
- The Smoke-test Desk is never listed. A bad date answers 422; signed out answers 401.

## Shape

```json
{
  "date": "2026-12-01",
  "readonly": false,
  "spaces": [
    {"id": "a1-d1", "kind": "desk", "area": "hall", "label": "Desk 1", "state": "free", "owner": null},
    {"id": "mr1", "kind": "room", "label": "Meeting Room", "capacity": 8, "state": "partly_booked", "slots": [{"start": "09:00", "end": "09:30", "state": "free", "owner": null}, {"start": "10:00", "end": "10:30", "state": "taken", "owner": {"initials": "RK", "name": "Rahim Khan"}}]}
  ]
}
```

States: `free`, `mine`, `taken` (with `owner` initials and name), `partly_booked` (rooms only), `blocked`. Desks are `mine` or `taken` once booked (see [desk-booking.md](desk-booking.md)); `mine` has `owner: null`, `taken` has `{"initials": "RK", "name": "Rahim Khan"}`. A room's Slots follow the same rule. The room itself is `mine` when the viewer holds any Slot, `taken` when every Slot is held by others, `partly_booked` when some are, else `free` (see [room-booking.md](room-booking.md)). `blocked` is a Space under an active Block for that date (see [blocks.md](blocks.md)): a Desk has `owner: null`, and a blocked Meeting Room is `blocked` with every Slot `blocked`. An Office Block blocks every listed Space.

## CLI

```bash
uv run python scripts/devicedesk-ctl state --date 2026-12-01
uv run python scripts/devicedesk-ctl state --date 2026-12-01 --diff .evidence/state-2026-12-01.json
uv run python scripts/devicedesk-ctl doctor
```

`state` saves `state-<date>.json` in `.evidence/` (a second capture of the same date gets `-2`) and, with `--diff`, `state-diff-<date>.json` listing `changed`, `added` and `removed` Spaces.

## Gotchas

- `state` never imports app code; it calls this endpoint with the saved session.
- `--diff` takes a path as given, or a name inside `.evidence/`. A missing or non-State file is an error with `next: ... state`.
- `--dry-run` fetches and prints the State but writes nothing.
