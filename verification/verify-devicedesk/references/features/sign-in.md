# Sign in (test login)

## Sub-features

- Test login as `member`, `admin` or any email (Admin comes from the configured admin list, matched in any letter case).
- Sign-out.
- Signed-out visitors are sent to `/login?next=<path>` and back after sign-in.
- Test login exists only with `DEVICEDESK_ENV=development` and `DEVICEDESK_TEST_LOGIN=1`; production refuses to start with the setting present.
- Entra sign-in is not built yet.

## User path

`/login` (buttons "Sign in as a member", "Sign in as an admin", an email field) → `/test-login?as=<who>&next=<path>` → 303 to the page.

## CLI

```bash
uv run python scripts/devicedesk-ctl login --as member
uv run python scripts/devicedesk-ctl login --as admin
uv run python scripts/devicedesk-ctl login --as rk@example.com
```

`login` replaces the saved session. Signed out, `goto` answers with `next: ... login --as member`; so does `state` (HTTP 401).

## Selectors

- Page heading `h1` "Sign in".
- `form.login-form button[name=as][value=member|admin]`, `input#email[name=as]`.
- Signed in: `.who-email` (the email) and the "Sign out" button in `header .who`.

## Gotchas

- Member email is `member@devicedesk.test`; admin is `admin@devicedesk.test`.
- `login` talks to `/test-login` over HTTP with Playwright's request context, so it works without Chromium.
- A 404 from `/test-login` means test login is off on that app. Run `doctor`.
