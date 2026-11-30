# Identity

## Sub-features

- Test login in development: `/test-login?as=member|admin|<email>[&next=/path]`. Absent unless `DEVICEDESK_TEST_LOGIN=1` in development.
- Sessions: a signed cookie, `devicedesk_session`, valid 14 days.
- Admin resolution: an email on the admin list (`DEVICEDESK_ADMIN_EMAILS`, any letter case) is an Admin. Development defaults to `admin@devicedesk.test`.
- Sign-out: `POST /logout`.
- Signed-out visitors are sent to `/login?next=<path>`.

## User path

Open any page signed out, land on `/login`, choose "Sign in as a member" or "admin", return to the page asked for. The header shows the email and a "Sign out" button.

## CLI commands

```bash
uv run python scripts/devicedesk-ctl serve
uv run python scripts/devicedesk-ctl login --as member      # member@devicedesk.test
uv run python scripts/devicedesk-ctl login --as admin       # admin@devicedesk.test
uv run python scripts/devicedesk-ctl login --as rk@example.com
uv run python scripts/devicedesk-ctl goto floor-plan        # signed out: fails, next is login
```

`login` returns the email and name the header shows.

## Selectors

- Header identity: `.who-email` (its `title` is the display name), sign-out button `.who button`.
- Login page: `.login-form`, buttons "Sign in as a member" and "Sign in as an admin", `#email`.

## Gotchas

- `login` against a server without test login fails (`/test-login` is 404); the next command is `serve`.
- An unknown identity (`--as "nobody at all"`) is refused with 400.
- `next` only accepts local paths; `//evil.example` falls back to `/`.
