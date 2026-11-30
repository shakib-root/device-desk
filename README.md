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
