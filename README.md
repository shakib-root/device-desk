# DeviceDesk

Desk and Meeting Room booking for the team's office. See `CLAUDE.md` for how the repo is built and checked.

## Run it locally (WSL)

```
uv sync
DEVICEDESK_ENV=development DEVICEDESK_TEST_LOGIN=1 uv run devicedesk
```

Open http://127.0.0.1:8000, then sign in through test login as a member, an admin, or an email: `/test-login?as=member`, `/test-login?as=admin`, `/test-login?as=someone@example.com`. Admin status comes from `DEVICEDESK_ADMIN_EMAILS` (comma-separated; development defaults to `admin@devicedesk.test`).

## Settings

| Variable | Meaning |
|---|---|
| `DEVICEDESK_ENV` | `development` or `production`. Defaults to `production`. |
| `DEVICEDESK_SESSION_SECRET` | Required in production: at least 32 characters. Development falls back to a fixed key. |
| `DEVICEDESK_TEST_LOGIN` | `1` turns test login on, in development only. Production refuses to start if the variable is present at all. |
| `DEVICEDESK_ADMIN_EMAILS` | Admin list, matched in any letter case. |
| `DEVICEDESK_DATABASE` | SQLite file. Defaults to `devicedesk.sqlite3`. |
| `DEVICEDESK_LAYOUT` | Optional path to a Layout file replacing the bundled `layout.yaml`. |
| `DEVICEDESK_HOST`, `DEVICEDESK_PORT` | Where to listen. Default `127.0.0.1:8000`. |

The Layout data is `src/devicedesk/layout/layout.yaml`. A bad Layout stops startup with a message saying what to fix.

## Deploy

Every merge to `main` runs the `deploy` workflow: it builds the `Dockerfile` image on Fly, tags it with the git SHA, deploys it to `https://nc-devicedesk.fly.dev` and waits for `/healthz` and `/readyz`. It keeps the deploy log and both JSON answers as the `deploy-evidence-<sha>` workflow artifact. `fly.toml` and ADR 0003 fix the size: one auto-suspending 256 MB machine in Singapore, with SQLite on a 1 GB volume at `/data`. `devicedesk` applies Alembic migrations on every start.

The deploy reads one Actions secret, `FLY_API_TOKEN`. Every runtime secret lives on Fly only and is never committed. The workflow creates `DEVICEDESK_SESSION_SECRET` there the first time. Set the rest once, by hand, with `fly secrets set --app nc-devicedesk`: `DEVICEDESK_ADMIN_EMAILS`, and, when the features that read them land, `ENTRA_TENANT_ID`, `ENTRA_CLIENT_ID`, `ENTRA_CLIENT_SECRET`, `SMOKE_TOKEN` and `METRICS_TOKEN`. Create the app once with `fly apps create nc-devicedesk`.

Run the `suspend-check` workflow by hand after the first deploy to confirm the machine suspends when idle and wakes on the next request. If it fails, set `auto_stop_machines = "stop"` in `fly.toml` and `scripts/check_fly.py`, and update ADR 0003.
