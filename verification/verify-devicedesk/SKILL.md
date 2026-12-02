---
name: verify-devicedesk
description: Verify a DeviceDesk change by driving the running app through devicedesk-ctl and collecting Evidence. Use before you finish any ticket, when asked to check a feature works, or to capture screenshots and State for a pull request.
---

# Verify DeviceDesk

Verify through `devicedesk-ctl`, never through a hand-written Playwright script. It runs the app, signs in, opens pages, reads the State, takes screenshots and writes the Evidence manifest for you.

```bash
uv run python scripts/devicedesk-ctl <command> [options]
```

Output is JSON. Add `--human` to read it yourself. Every command that writes accepts `--dry-run`. Every error carries a `next` field with the command to run.

## Verify a change in five steps

1. `reset` starts this checkout's app on an empty database (test login on, a free port). `seed --scenario empty` does the same and names the scenario. `doctor` then confirms Chromium launches and reports the running app's `git_sha`, which must be your checkout's `git rev-parse HEAD`.
2. `login --as member` (or `admin`, or any email) signs in through test login.
3. `goto floor-plan [--area hall|square-room|meeting-rooms] [--date YYYY-MM-DD]` opens the page. `goto my-bookings` opens My bookings and lists each Booking with its id; `goto admin [--date YYYY-MM-DD]` opens the admin view as an Admin and lists each hold with its Booking id (a Member gets an error); see `references/features/admin.md`. `book desk <id> --date YYYY-MM-DD` books a Desk as the signed-in Member (`--dry-run` checks without booking) and leaves the Area page open for `screenshot`; see `references/features/desk-booking.md`. `book room mr1 --date YYYY-MM-DD --start HH:MM --end HH:MM` books the Meeting Room (same `--dry-run`) and leaves its timeline open; see `references/features/room-booking.md`. `cancel <booking-id>` cancels one of your Bookings, or anyone's as an Admin (same `--dry-run`) and leaves My bookings open; see `references/features/my-bookings.md`. As an Admin, `block <desk|room|office> [<id>] --from D --to D` Blocks a Space or the Office (`--dry-run` returns the preview of Bookings it would cancel) and `lift <block-id>` lifts one; see `references/features/blocks.md`.
4. Check the result:
   - `state --date YYYY-MM-DD` is the JSON of every Space, with no scraping. `state --diff <earlier.json>` also writes a `state-diff`.
   - `snapshot` is the accessibility tree: what a screen-reader user gets.
   - `console`, `network-log` and `server-log --tail 50` show errors.
5. `screenshot <name>.png --viewport desktop` and again with `--viewport phone`. Use `--trace` for a Playwright trace. Finish with `cleanup` (it stops the app and keeps `.evidence/`).

## Evidence

`state`, `screenshot` (and `--trace`) and the `--save` flag on `console`, `network-log` and `server-log` write into `.evidence/` and add an entry to `.evidence/manifest.json`. Nothing else is needed for `docs/process/evidence.md`: UI changes need a `desktop` and a `phone` screenshot, and a `state` or `state-diff` where the State changes. A screenshot path starting with `feedback/` is written there as given and is not Evidence (the persona walkthroughs use it).

## The Feature Map

[references/features/README.md](references/features/README.md) links one file per feature: sub-features, user path, CLI commands, selectors and gotchas. A pull request that changes a feature updates its file.

## Gotchas

- State lives in `.devicedesk-ctl/` (gitignored): the app's database and log, the signed-in session, the open page and the browser log. `reset`, `seed` and `cleanup` clear it. Set `DEVICEDESK_CTL_HOME` or `DEVICEDESK_CTL_EVIDENCE` to move it.
- Each browser command opens a fresh Chromium with the saved session. `screenshot`, `snapshot` and `wait-settle` reload the page `goto` last opened; there is no click or type command yet.
- The app uses the real clock, so "today" is today in Asia/Dhaka. Pick dates with `--date`; Fridays and Saturdays aren't Work Days.
- Only the `empty` scenario exists. Bookings and Blocks have no scenarios yet: make them with `book` and `block`.
- `doctor` checks the app first, then Chromium, and always runs both. With no app its `next` is `reset`, even if Chromium is also broken.
- If `doctor` says Chromium can't start, a human must install the system libraries it names (`sudo apt-get install ...`). Agents can't.
- Point `doctor` or `state` at another app with `--url`; production allows only Entra sign-in, so `login` fails there by design.
