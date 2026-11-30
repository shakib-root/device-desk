# Feature Map

One file per feature that exists. Each lists sub-features, the user path, the `devicedesk-ctl` commands that verify it, selectors, and gotchas. Change a feature, update its file.

| Feature | File | Code |
|---|---|---|
| Sign in (test login) | [sign-in.md](sign-in.md) | `identity`, `web/_session.py`, `web/_settings.py` |
| Office Overview | [office-overview.md](office-overview.md) | `web`, `layout`, `booking` |
| Area Floor Plan | [area-floor-plan.md](area-floor-plan.md) | `web`, `layout`, `booking` |
| Meeting Room page | [meeting-room.md](meeting-room.md) | `web`, `layout`, `booking` |
| State endpoint | [state-endpoint.md](state-endpoint.md) | `booking`, `web/_app.py` |
| Ops: health, readiness, logs, deploy | [ops.md](ops.md) | `ops`, `web/_server.py`, `fly.toml`, `.github/workflows/deploy.yml` |

Not features yet, so no file: booking, cancelling, My bookings, Blocks and the admin view.
