import html
import re
import shutil
from pathlib import Path
from urllib.parse import quote, urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, sync_playwright

from devdriver import jsonv
from devicedesk_ctl import server
from devicedesk_ctl.browser import (
    chromium_version,
    open_page,
    read_browser_log,
    settle,
)
from devicedesk_ctl.contract import Args, CtlError, Result, invoke
from devicedesk_ctl.state_diff import diff_states
from devicedesk_ctl.workspace import (
    PERSONA_OUTPUT_PREFIX,
    Workspace,
    evidence_file,
    read_json,
    record_evidence,
    unused_name,
    write_json,
)

SCENARIOS = {"empty": "No Bookings and no Blocks: every Space is free."}
AREA_PATHS = {
    "overview": "/",
    "hall": "/areas/hall",
    "square-room": "/areas/square-room",
    "meeting-rooms": "/meeting-rooms",
}
PAGES = ("floor-plan", "my-bookings", "admin")
ADMIN_PATH = "/admin"
PAGE_PATHS = {"my-bookings": "/my-bookings", "admin": ADMIN_PATH}
SIGN_IN_PATH = "/login"
ADMIN_CANCELLED_TEXT = "Cancelled by admin"
FORBIDDEN = 403
SIGN_IN_NEXT = invoke("login", "--as", "member")
SCREENSHOT_EXAMPLE = invoke("screenshot", "floor-plan.png", "--viewport", "desktop")
DEFAULT_TAIL = 50
CONFIRM_BUTTON = "Confirm booking"
CANCEL_BUTTON = "Confirm cancellation"
SUBJECT = re.compile(r'class="booking-subject">(?P<subject>.*?)</p>', re.DOTALL)
REDIRECT_STATUSES = (301, 302, 303, 307, 308)
TAG = re.compile(r"<[^>]+>")
OFFICE_SCOPE = "office"
BLOCK_BUTTON = "Confirm Block"
BLOCK_EXAMPLE_IDS = {
    "desk": ("a1-d3", "--from", "YYYY-MM-DD", "--to", "YYYY-MM-DD"),
    "room": ("mr1", "--from", "YYYY-MM-DD", "--to", "YYYY-MM-DD"),
    "office": ("--from", "YYYY-MM-DD", "--to", "YYYY-MM-DD"),
}
BLOCK_KIND = re.compile(r'data-block-kind="(?P<kind>[a-z]+)"')
AFFECTED = re.compile(
    r'<li class="affected-booking" data-affected-booking-id="(?P<id>\d+)">(?P<text>.*?)</li>',
    re.DOTALL,
)
REFUSAL = re.compile(r'data-refusal="(?P<reason>[a-z_]+)"[^>]*>(?P<message>.*?)</p>', re.DOTALL)


def dry_run(summary: str, would: list[str]) -> Result:
    return {
        "ok": True,
        "dry_run": True,
        "summary": f"Dry run: {summary}",
        "would": list(would),
    }


def doctor(workspace: Workspace, args: Args) -> Result:
    checks: list[jsonv.JSON] = []
    next_command: str | None = None
    url: str | None = None
    git_sha: str | None = None
    try:
        url = server.target_url(workspace, args.maybe("url"))
        git_sha = server.running_git_sha(url)
    except CtlError as error:
        checks.append({"name": "app", "ok": False, "detail": error.message})
        next_command = error.next_command
    except server.UnreachableError as error:
        checks.append({"name": "app", "ok": False, "detail": str(error)})
        next_command = invoke("reset")
    else:
        checks.append({"name": "app", "ok": True, "detail": f"{url} is running {git_sha}"})
    try:
        version = chromium_version()
    except CtlError as error:
        checks.append({"name": "chromium", "ok": False, "detail": error.message})
        next_command = next_command or error.next_command
    else:
        checks.append({"name": "chromium", "ok": True, "detail": f"Chromium {version} launches"})
    result: Result = {
        "ok": next_command is None,
        "summary": "Everything works." if next_command is None else "Something needs fixing.",
        "checks": checks,
        "url": url,
        "git_sha": git_sha,
    }
    if next_command is not None:
        result["next"] = next_command
    return result


def _reset_paths(workspace: Workspace) -> list[Path]:
    database = workspace.database
    return [
        database,
        database.with_name(f"{database.name}-wal"),
        database.with_name(f"{database.name}-shm"),
        workspace.session_file,
        workspace.page_file,
        workspace.browser_log_file,
    ]


def _would_reset(workspace: Workspace) -> list[str]:
    would: list[str] = []
    running = server.read_server(workspace)
    if running is not None and server.alive(running.pid):
        would.append(f"stop the app (pid {running.pid})")
    would.extend(f"delete {path}" for path in _reset_paths(workspace) if path.exists())
    would.append("start a fresh app with an empty database")
    return would


def _fresh_app(workspace: Workspace, port: int | None) -> server.ServerInfo:
    server.stop(workspace)
    for path in _reset_paths(workspace):
        path.unlink(missing_ok=True)
    return server.start(workspace, port)


def reset(workspace: Workspace, args: Args) -> Result:
    if args.flag("dry_run"):
        return dry_run("reset would restart the app on an empty database.", _would_reset(workspace))
    info = _fresh_app(workspace, args.number("port"))
    return {
        "ok": True,
        "summary": f"The app is running at {info.url} on an empty database.",
        "url": info.url,
        "pid": info.pid,
        "git_sha": info.git_sha,
    }


def seed(workspace: Workspace, args: Args) -> Result:
    scenario = args.text("scenario")
    if scenario not in SCENARIOS:
        known = ", ".join(sorted(SCENARIOS))
        raise CtlError(
            f"There's no scenario '{scenario}'. The scenarios are: {known}.",
            invoke("seed", "--scenario", sorted(SCENARIOS)[0]),
        )
    if args.flag("dry_run"):
        return dry_run(
            f"seed would load the '{scenario}' scenario.",
            [*_would_reset(workspace), f"load scenario '{scenario}': {SCENARIOS[scenario]}"],
        )
    info = _fresh_app(workspace, args.number("port"))
    return {
        "ok": True,
        "summary": f"Scenario '{scenario}' is loaded at {info.url}.",
        "scenario": scenario,
        "description": SCENARIOS[scenario],
        "url": info.url,
        "pid": info.pid,
        "git_sha": info.git_sha,
    }


def _unreachable(url: str, error: PlaywrightError) -> CtlError:
    return CtlError(f"{url} didn't answer: {str(error).splitlines()[0]}", invoke("doctor"))


def login(workspace: Workspace, args: Args) -> Result:
    who = args.text("as_who")
    url = server.target_url(workspace, args.maybe("url"))
    if args.flag("dry_run"):
        return dry_run(
            f"login would sign in as '{who}' at {url}.",
            [f"write the signed-in session to {workspace.session_file}"],
        )
    with sync_playwright() as playwright:
        context = playwright.request.new_context()
        try:
            response = context.get(f"{url}/test-login", params={"as": who}, max_redirects=0)
            status = response.status
            if status == 303:
                workspace.home.mkdir(parents=True, exist_ok=True)
                context.storage_state(path=workspace.session_file)
        except PlaywrightError as error:
            raise _unreachable(url, error) from error
        finally:
            context.dispose()
    if status == 404:
        raise CtlError(
            f"{url} has test login switched off, so devicedesk-ctl can't sign in there.",
            invoke("doctor"),
        )
    if status != 303:
        raise CtlError(
            f"Test login refused '{who}' (HTTP {status}). Use member, admin or an email address.",
            invoke("login", "--as", "member"),
        )
    return {"ok": True, "summary": f"Signed in as {who}.", "as": who, "url": url}


def _page_path(page: str, area: str | None, date: str | None) -> str:
    path = AREA_PATHS[area or "overview"] if page == "floor-plan" else PAGE_PATHS[page]
    return f"{path}?date={date}" if date else path


def goto(workspace: Workspace, args: Args) -> Result:
    page_name = args.text("page")
    area = args.maybe("area")
    if area and page_name != "floor-plan":
        raise CtlError(
            f"--area only applies to floor-plan, not {page_name}.",
            invoke("goto", "floor-plan", "--area", area),
        )
    base = server.target_url(workspace, args.maybe("url"))
    target = f"{base}{_page_path(page_name, area, args.maybe('date'))}"
    if args.flag("dry_run"):
        return dry_run(
            f"goto would open {target}.",
            [f"remember the page in {workspace.page_file}", "append to the browser log"],
        )
    with open_page(workspace, "goto") as page:
        try:
            response = page.goto(target)
        except PlaywrightError as error:
            raise _unreachable(base, error) from error
        settle(page)
        final = page.url
        title = page.title()
        status = response.status if response else 0
        listed = _read_bookings(page) if page_name == "my-bookings" and status < 400 else None
        holds = _read_holds(page) if page_name == "admin" and status < 400 else None
        blocks = _read_blocks(page) if page_name == "admin" and status < 400 else None
    if urlsplit(final).path == SIGN_IN_PATH:
        raise CtlError("The app sent you to the sign-in page: you aren't signed in.", SIGN_IN_NEXT)
    if page_name == "admin" and status == FORBIDDEN:
        raise CtlError(
            "Only Admins can open admin, and you are signed in as a Member.",
            invoke("login", "--as", "admin"),
        )
    if status >= 400:
        raise CtlError(
            f"{page_name} answered HTTP {status} at {target}.", invoke("goto", "floor-plan")
        )
    write_json(workspace.page_file, {"url": final})
    result: Result = {
        "ok": True,
        "summary": f"At {final} ({title}).",
        "url": final,
        "status": status,
        "title": title,
    }
    if listed is not None:
        result["bookings"] = listed
    if holds is not None:
        result["holds"] = holds
    if blocks is not None:
        result["blocks"] = blocks
    return result


def _read_bookings(page: Page) -> list[jsonv.JSON]:
    found: list[jsonv.JSON] = []
    for item in page.locator("li[data-booking-id]").all():
        found.append(
            {
                "id": int(item.get_attribute("data-booking-id") or "0"),
                "date": item.get_attribute("data-date") or "",
                "where": item.locator(".booking-where").inner_text(),
                "when": item.locator(".booking-when").inner_text(),
                "status": item.get_attribute("data-booking-status") or "",
                "status_text": item.locator(".booking-status").inner_text(),
                "can_cancel": item.locator("[data-cancel-link]").count() > 0,
            }
        )
    return found


def _read_holds(page: Page) -> list[jsonv.JSON]:
    found: list[jsonv.JSON] = []
    for item in page.locator("[data-hold-booking-id]").all():
        found.append(
            {
                "booking_id": int(item.get_attribute("data-hold-booking-id") or "0"),
                "space": item.get_attribute("data-space-id") or "",
                "owner": item.get_attribute("data-owner") or "",
                "times": item.locator(".hold-times").inner_text(),
                "can_cancel": item.locator("[data-cancel-link]").count() > 0,
            }
        )
    return found


def _booking_error(reason: str, message: str, date: str) -> CtlError:
    if reason in {"desk_taken", "already_booked_that_day", "blocked"}:
        return CtlError(message, invoke("state", "--date", date))
    return CtlError(message, invoke("state"))


def _text_of(markup: str) -> str:
    return " ".join(html.unescape(TAG.sub("", markup)).split())


def _fetch_page(workspace: Workspace, target: str, base: str) -> tuple[int, str]:
    with sync_playwright() as playwright:
        context = playwright.request.new_context(
            storage_state=workspace.session_file if workspace.session_file.exists() else None
        )
        try:
            response = context.get(target, max_redirects=0)
            return response.status, response.text()
        except PlaywrightError as error:
            raise _unreachable(base, error) from error
        finally:
            context.dispose()


def _preview_booking(workspace: Workspace, target: str, desk_id: str, date: str) -> Result:
    base = target.split("/desks/", maxsplit=1)[0]
    status, body = _fetch_page(workspace, target, base)
    if status in REDIRECT_STATUSES:
        raise CtlError("The app sent you to the sign-in page: you aren't signed in.", SIGN_IN_NEXT)
    if status == 404:
        raise CtlError(
            f"The app has no Desk '{desk_id}'. List the ids with state.", invoke("state")
        )
    found = REFUSAL.search(body)
    if found is not None:
        raise _booking_error(found.group("reason"), _text_of(found.group("message")), date)
    if status >= 400:
        raise CtlError(
            f"The booking page answered HTTP {status}.", invoke("server-log", "--tail", "20")
        )
    return dry_run(
        f"book would book Desk {desk_id} for {date}.",
        [f"open {target}", f"press Confirm booking for {desk_id} on {date}"],
    )


def _room_error(message: str, date: str) -> CtlError:
    return CtlError(message, invoke("state", "--date", date))


def _preview_room_booking(
    workspace: Workspace, target: str, room_id: str, date: str, when: str
) -> Result:
    base = target.split("/rooms/", maxsplit=1)[0]
    status, body = _fetch_page(workspace, target, base)
    if status in REDIRECT_STATUSES:
        raise CtlError("The app sent you to the sign-in page: you aren't signed in.", SIGN_IN_NEXT)
    if status == 404:
        raise CtlError(
            f"The app has no Meeting Room '{room_id}'. List the ids with state.", invoke("state")
        )
    found = REFUSAL.search(body)
    if found is not None:
        raise _room_error(_text_of(found.group("message")), date)
    if status >= 400:
        raise CtlError(
            f"The booking page answered HTTP {status}.", invoke("server-log", "--tail", "20")
        )
    return dry_run(
        f"book would book {room_id} for {when}.",
        [f"open {target}", f"press Confirm booking for {room_id} on {when}"],
    )


def _raise_if_room_refused(page: Page, status: int, room_id: str, date: str) -> None:
    if urlsplit(page.url).path == SIGN_IN_PATH:
        raise CtlError("The app sent you to the sign-in page: you aren't signed in.", SIGN_IN_NEXT)
    refusal = page.locator("[data-refusal]")
    if refusal.count():
        raise _room_error(_text_of(refusal.first.inner_text()), date)
    if status == 404:
        raise CtlError(
            f"The app has no Meeting Room '{room_id}'. List the ids with state.", invoke("state")
        )
    if status >= 400:
        raise CtlError(
            f"The booking page answered HTTP {status}.", invoke("server-log", "--tail", "20")
        )


def _book_room(workspace: Workspace, args: Args) -> Result:
    room_id = args.text("space_id")
    date = args.text("date")
    start = args.maybe("start")
    end = args.maybe("end")
    if start is None or end is None:
        raise CtlError(
            "Say when to book: add --start HH:MM and --end HH:MM "
            "(30-minute Slots from 09:00 to 18:00, up to 2 hours).",
            invoke("book", "room", room_id, "--date", date, "--start", "10:00", "--end", "11:00"),
        )
    base = server.target_url(workspace, args.maybe("url"))
    when = f"{date} {start}-{end}"
    target = f"{base}/rooms/{quote(room_id, safe='')}/book?date={date}&start={start}&end={end}"
    if args.flag("dry_run"):
        return _preview_room_booking(workspace, target, room_id, date, when)
    with open_page(workspace, "book") as page:
        try:
            response = page.goto(target)
        except PlaywrightError as error:
            raise _unreachable(base, error) from error
        settle(page)
        _raise_if_room_refused(page, response.status if response else 0, room_id, date)
        subject = _text_of(page.locator(".booking-subject").inner_text())
        page.get_by_role("button", name=CONFIRM_BUTTON).click()
        settle(page)
        _raise_if_room_refused(page, 200, room_id, date)
        final = page.url
    write_json(workspace.page_file, {"url": final})
    return {
        "ok": True,
        "summary": f"Booked: {subject}.",
        "room": room_id,
        "date": date,
        "start": start,
        "end": end,
        "url": final,
    }


def book(workspace: Workspace, args: Args) -> Result:
    desk_id = args.text("space_id")
    date = args.text("date")
    if args.text("kind") == "room":
        return _book_room(workspace, args)
    if args.maybe("start") or args.maybe("end"):
        raise CtlError(
            "--start and --end only apply to rooms, not Desks: a Desk is booked for the whole day.",
            invoke("book", "desk", desk_id, "--date", date),
        )
    base = server.target_url(workspace, args.maybe("url"))
    target = f"{base}/desks/{quote(desk_id, safe='')}/book?date={date}"
    if args.flag("dry_run"):
        return _preview_booking(workspace, target, desk_id, date)
    with open_page(workspace, "book") as page:
        try:
            response = page.goto(target)
        except PlaywrightError as error:
            raise _unreachable(base, error) from error
        settle(page)
        _raise_if_refused(page, response.status if response else 0, desk_id, date)
        page.get_by_role("button", name=CONFIRM_BUTTON).click()
        settle(page)
        _raise_if_refused(page, 200, desk_id, date)
        final = page.url
        label = page.locator(f'[data-desk-id="{desk_id}"]').get_attribute("aria-label")
    write_json(workspace.page_file, {"url": final})
    return {
        "ok": True,
        "summary": f"Booked: {label or desk_id} on {date}.",
        "desk": desk_id,
        "date": date,
        "url": final,
    }


def _raise_if_refused(page: Page, status: int, desk_id: str, date: str) -> None:
    if urlsplit(page.url).path == SIGN_IN_PATH:
        raise CtlError("The app sent you to the sign-in page: you aren't signed in.", SIGN_IN_NEXT)
    refusal = page.locator("[data-refusal]")
    if refusal.count():
        reason = refusal.first.get_attribute("data-refusal") or "refused"
        raise _booking_error(reason, _text_of(refusal.first.inner_text()), date)
    if status == 404:
        raise CtlError(
            f"The app has no Desk '{desk_id}'. List the ids with state.", invoke("state")
        )
    if status >= 400:
        raise CtlError(
            f"The booking page answered HTTP {status}.", invoke("server-log", "--tail", "20")
        )


def _cancel_error(message: str) -> CtlError:
    return CtlError(message, invoke("goto", "my-bookings"))


def _preview_cancellation(workspace: Workspace, target: str, booking_id: int) -> Result:
    base = target.split("/bookings/", maxsplit=1)[0]
    status, body = _fetch_page(workspace, target, base)
    if status in REDIRECT_STATUSES:
        raise CtlError("The app sent you to the sign-in page: you aren't signed in.", SIGN_IN_NEXT)
    found = REFUSAL.search(body)
    if found is not None:
        raise _cancel_error(_text_of(found.group("message")))
    if status >= 400:
        raise CtlError(
            f"The cancel page answered HTTP {status}.", invoke("server-log", "--tail", "20")
        )
    subject = SUBJECT.search(body)
    what = _text_of(subject.group("subject")) if subject else f"Booking {booking_id}"
    return dry_run(
        f"cancel would cancel Booking {booking_id}: {what}.",
        [f"open {target}", f"press Confirm cancellation for Booking {booking_id}"],
    )


def _raise_if_cancel_refused(page: Page, status: int) -> None:
    if urlsplit(page.url).path == SIGN_IN_PATH:
        raise CtlError("The app sent you to the sign-in page: you aren't signed in.", SIGN_IN_NEXT)
    refusal = page.locator("[data-refusal]")
    if refusal.count():
        raise _cancel_error(_text_of(refusal.first.inner_text()))
    if status >= 400:
        raise CtlError(
            f"The cancel page answered HTTP {status}.", invoke("server-log", "--tail", "20")
        )


def cancel(workspace: Workspace, args: Args) -> Result:
    booking_id = args.number("booking_id")
    if booking_id is None:
        raise CtlError("Say which Booking to cancel.", invoke("goto", "my-bookings"))
    base = server.target_url(workspace, args.maybe("url"))
    target = f"{base}/bookings/{booking_id}/cancel"
    if args.flag("dry_run"):
        return _preview_cancellation(workspace, target, booking_id)
    with open_page(workspace, "cancel") as page:
        try:
            response = page.goto(target)
        except PlaywrightError as error:
            raise _unreachable(base, error) from error
        settle(page)
        _raise_if_cancel_refused(page, response.status if response else 0)
        what = _text_of(page.locator(".booking-subject").inner_text())
        page.get_by_role("button", name=CANCEL_BUTTON).click()
        settle(page)
        _raise_if_cancel_refused(page, 200)
        final = page.url
        entry = page.locator(f'li[data-booking-id="{booking_id}"] .booking-status')
        outcome = entry.inner_text() if entry.count() else ""
        gone_from_admin_page = (
            urlsplit(final).path == ADMIN_PATH
            and not page.locator(f'[data-hold-booking-id="{booking_id}"]').count()
        )
        if gone_from_admin_page:
            outcome = ADMIN_CANCELLED_TEXT
    write_json(workspace.page_file, {"url": final})
    return {
        "ok": True,
        "summary": f"Cancelled Booking {booking_id}: {what}.",
        "booking": booking_id,
        "status": outcome,
        "url": final,
    }


def _read_blocks(page: Page) -> list[jsonv.JSON]:
    found: list[jsonv.JSON] = []
    for item in page.locator("li[data-block-id]").all():
        found.append(
            {
                "id": int(item.get_attribute("data-block-id") or "0"),
                "scope": item.get_attribute("data-block-scope") or "",
                "kind": item.get_attribute("data-block-kind") or "",
                "from": item.get_attribute("data-from") or "",
                "to": item.get_attribute("data-to") or "",
                "what": item.locator(".block-scope").inner_text(),
                "when": item.locator(".block-range").inner_text(),
            }
        )
    return found


def _block_error(reason: str, message: str, kind: str) -> CtlError:
    if reason == "not_admin":
        return CtlError(message, invoke("login", "--as", "admin"))
    if reason == "unknown_space":
        return CtlError(message, invoke("state"))
    return CtlError(message, invoke("block", kind, *BLOCK_EXAMPLE_IDS[kind]))


def _block_scope(args: Args) -> str:
    kind = args.text("kind")
    space_id = args.maybe("space_id")
    if kind == "office":
        if space_id is not None:
            raise CtlError(
                "An Office Block covers every Space, so it takes no id.",
                invoke(
                    "block",
                    "office",
                    "--from",
                    args.text("from_date"),
                    "--to",
                    args.text("to_date"),
                ),
            )
        return OFFICE_SCOPE
    if space_id is None:
        raise CtlError(
            f"Say which {kind} to block. The state command lists the ids.",
            invoke("block", kind, *BLOCK_EXAMPLE_IDS[kind]),
        )
    return space_id


def _read_preview(body: str) -> tuple[str, list[str]]:
    kind = BLOCK_KIND.search(body)
    affected = [
        f"Booking {found.group('id')}: {_text_of(found.group('text'))}"
        for found in AFFECTED.finditer(body)
    ]
    return (kind.group("kind") if kind else ""), affected


def _wrong_kind(kind: str, found: str, scope: str) -> CtlError:
    return CtlError(
        f"'{scope}' is a {found}, not a {kind}.",
        invoke("block", found, scope, "--from", "YYYY-MM-DD", "--to", "YYYY-MM-DD"),
    )


def _preview_block(workspace: Workspace, target: str, kind: str, scope: str) -> Result:
    base = target.split("/admin/", maxsplit=1)[0]
    status, body = _fetch_page(workspace, target, base)
    if status in REDIRECT_STATUSES:
        raise CtlError("The app sent you to the sign-in page: you aren't signed in.", SIGN_IN_NEXT)
    refusal = REFUSAL.search(body)
    if refusal is not None:
        raise _block_error(refusal.group("reason"), _text_of(refusal.group("message")), kind)
    if status >= 400:
        raise CtlError(
            f"The Block preview answered HTTP {status}.", invoke("server-log", "--tail", "20")
        )
    found, affected = _read_preview(body)
    if found != kind:
        raise _wrong_kind(kind, found, scope)
    result = dry_run(
        f"block would Block {scope} and cancel {len(affected)} Booking(s).",
        [f"open {target}", f"press {BLOCK_BUTTON} for {scope}"],
    )
    result["cancels"] = list(affected)
    return result


def _raise_if_block_refused(page: Page, kind: str) -> None:
    if urlsplit(page.url).path == SIGN_IN_PATH:
        raise CtlError("The app sent you to the sign-in page: you aren't signed in.", SIGN_IN_NEXT)
    refusal = page.locator("[data-refusal]")
    if refusal.count():
        reason = refusal.first.get_attribute("data-refusal") or "refused"
        raise _block_error(reason, _text_of(refusal.first.inner_text()), kind)


def block(workspace: Workspace, args: Args) -> Result:
    kind = args.text("kind")
    scope = _block_scope(args)
    first = args.text("from_date")
    last = args.text("to_date")
    base = server.target_url(workspace, args.maybe("url"))
    target = f"{base}/admin/blocks/new?scope={quote(scope, safe='')}&from={first}&to={last}"
    if args.flag("dry_run"):
        return _preview_block(workspace, target, kind, scope)
    with open_page(workspace, "block") as page:
        try:
            response = page.goto(target)
        except PlaywrightError as error:
            raise _unreachable(base, error) from error
        settle(page)
        _raise_if_block_refused(page, kind)
        if response is not None and response.status >= 400:
            raise CtlError(
                f"The Block preview answered HTTP {response.status}.",
                invoke("server-log", "--tail", "20"),
            )
        found, affected = _read_preview(page.content())
        if found != kind:
            raise _wrong_kind(kind, found, scope)
        subject = _text_of(page.locator(".booking-subject").inner_text())
        page.get_by_role("button", name=BLOCK_BUTTON).click()
        settle(page)
        _raise_if_block_refused(page, kind)
        final = page.url
        listed = _read_blocks(page)
    created = [
        entry
        for entry in listed
        if jsonv.obj(entry)["scope"] == scope
        and jsonv.obj(entry)["from"] == first
        and jsonv.obj(entry)["to"] == last
    ]
    block_id = jsonv.obj(created[-1])["id"] if created else None
    write_json(workspace.page_file, {"url": final})
    return {
        "ok": True,
        "summary": f"Blocked {subject}: {len(affected)} Booking(s) cancelled.",
        "block": block_id,
        "scope": scope,
        "from": first,
        "to": last,
        "cancelled": list(affected),
        "url": final,
    }


def _lift_error(message: str) -> CtlError:
    return CtlError(message, invoke("goto", "admin"))


def _admin_page_body(workspace: Workspace, base: str) -> str:
    status, body = _fetch_page(workspace, f"{base}{ADMIN_PATH}", base)
    if status in REDIRECT_STATUSES:
        raise CtlError("The app sent you to the sign-in page: you aren't signed in.", SIGN_IN_NEXT)
    refusal = REFUSAL.search(body)
    if refusal is not None:
        raise _block_error(refusal.group("reason"), _text_of(refusal.group("message")), "office")
    return body


def lift(workspace: Workspace, args: Args) -> Result:
    block_id = args.number("block_id")
    if block_id is None:
        raise _lift_error("Say which Block to lift.")
    base = server.target_url(workspace, args.maybe("url"))
    unknown = f"There's no active Block {block_id}. goto admin lists the active Blocks."
    if args.flag("dry_run"):
        if f'data-block-id="{block_id}"' not in _admin_page_body(workspace, base):
            raise _lift_error(unknown)
        return dry_run(
            f"lift would lift Block {block_id}. Cancelled Bookings stay cancelled.",
            [f"open {base}{ADMIN_PATH}", f"press Lift for Block {block_id}"],
        )
    with open_page(workspace, "lift") as page:
        try:
            page.goto(f"{base}{ADMIN_PATH}")
        except PlaywrightError as error:
            raise _unreachable(base, error) from error
        settle(page)
        _raise_if_block_refused(page, "office")
        entry = page.locator(f'li[data-block-id="{block_id}"]')
        if not entry.count():
            raise _lift_error(unknown)
        what = _text_of(entry.inner_text()).removesuffix(" Lift")
        entry.locator("button").click()
        settle(page)
        _raise_if_block_refused(page, "office")
        final = page.url
        still_listed = page.locator(f'li[data-block-id="{block_id}"]').count() > 0
    if still_listed:
        raise _lift_error(f"Block {block_id} is still listed after pressing Lift.")
    write_json(workspace.page_file, {"url": final})
    return {
        "ok": True,
        "summary": f"Lifted Block {block_id}: {what}. Cancelled Bookings stay cancelled.",
        "block": block_id,
        "url": final,
    }


def _current_page(workspace: Workspace) -> str:
    try:
        url = jsonv.text(jsonv.obj(read_json(workspace.page_file)).get("url"))
    except OSError, ValueError, TypeError:
        url = ""
    if not url:
        raise CtlError("No page is open yet.", invoke("goto", "floor-plan"))
    return url


def _read_earlier_state(workspace: Workspace, diff: str) -> jsonv.JSON:
    candidates = [Path(diff), workspace.evidence / diff]
    for candidate in candidates:
        if candidate.is_file():
            try:
                return read_json(candidate)
            except ValueError as error:
                raise CtlError(
                    f"{candidate} isn't valid JSON ({error}). Capture a State to diff against.",
                    invoke("state"),
                ) from error
    raise CtlError(
        f"There's no file '{diff}' to diff against (looked here and in .evidence/). "
        "Capture one first, then pass its path.",
        invoke("state"),
    )


def _fetch_state(workspace: Workspace, base: str, date: str | None) -> jsonv.JSON:
    with sync_playwright() as playwright:
        context = playwright.request.new_context(
            storage_state=workspace.session_file if workspace.session_file.exists() else None
        )
        try:
            response = context.get(f"{base}/api/state", params={"date": date} if date else None)
            status = response.status
            body = response.text()
        except PlaywrightError as error:
            raise _unreachable(base, error) from error
        finally:
            context.dispose()
    if status == 401:
        raise CtlError("The State endpoint says you aren't signed in.", SIGN_IN_NEXT)
    if status >= 400:
        raise CtlError(
            f"The State endpoint answered HTTP {status}: {body[:200]}",
            invoke("server-log", "--tail", "20"),
        )
    try:
        return jsonv.parse(body)
    except ValueError as error:
        raise CtlError(
            f"The State endpoint didn't return JSON: {error}", invoke("server-log", "--tail", "20")
        ) from error


def state(workspace: Workspace, args: Args) -> Result:
    diff = args.maybe("diff")
    earlier = _read_earlier_state(workspace, diff) if diff else None
    base = server.target_url(workspace, args.maybe("url"))
    payload = _fetch_state(workspace, base, args.maybe("date"))
    date = jsonv.text(jsonv.obj(payload).get("date"), "today")
    changes = diff_states(earlier, payload) if diff else None
    note = args.maybe("note")
    result: Result = {
        "ok": True,
        "summary": f"State for {date}.",
        "dry_run": args.flag("dry_run"),
        "state": payload,
    }
    if changes is not None:
        result["diff"] = changes
        result["summary"] = f"State for {date}, with {len(jsonv.arr(changes['changed']))} changed."
    if args.flag("dry_run"):
        return result
    name = unused_name(workspace, f"state-{date}", ".json")
    write_json(workspace.evidence / name, payload)
    record_evidence(workspace, "state", name, None, note or f"State for {date}")
    result["path"] = name
    if changes is not None:
        diff_name = unused_name(workspace, f"state-diff-{date}", ".json")
        write_json(workspace.evidence / diff_name, changes)
        record_evidence(workspace, "state-diff", diff_name, None, note or f"State diff for {date}")
        result["diff_path"] = diff_name
    return result


def snapshot(workspace: Workspace, args: Args) -> Result:
    target = _current_page(workspace)
    with open_page(workspace, "snapshot") as page:
        page.goto(target)
        settle(page)
        tree = page.locator("body").aria_snapshot()
        final = page.url
    return {
        "ok": True,
        "summary": f"Accessibility snapshot of {final}.",
        "url": final,
        "snapshot": tree,
    }


def _screenshot_target(workspace: Workspace, path: str) -> tuple[Path, str | None]:
    if not path.lower().endswith(".png"):
        raise CtlError(f"'{path}' must end in .png.", SCREENSHOT_EXAMPLE)
    if path.startswith(PERSONA_OUTPUT_PREFIX):
        if ".." in Path(path).parts:
            raise CtlError(f"'{path}' must not contain '..'.", SCREENSHOT_EXAMPLE)
        return workspace.root / path, None
    return evidence_file(workspace, path, SCREENSHOT_EXAMPLE), path


def screenshot(workspace: Workspace, args: Args) -> Result:
    viewport = args.text("viewport")
    target, evidence_name = _screenshot_target(workspace, args.text("path"))
    page_url = _current_page(workspace)
    trace_name = f"trace-{Path(args.text('path')).stem}.zip" if args.flag("trace") else None
    if args.flag("dry_run"):
        would = [f"write {target}"]
        if evidence_name is not None:
            would.append(f"add {evidence_name} to {workspace.manifest_file}")
        if trace_name is not None:
            would.append(f"write {workspace.evidence / trace_name}")
        return dry_run(f"screenshot would capture {page_url} at {viewport}.", would)
    with open_page(
        workspace,
        "screenshot",
        viewport,
        workspace.evidence / trace_name if trace_name else None,
    ) as page:
        page.goto(page_url)
        settle(page)
        target.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=target, full_page=True)
    note = args.maybe("note") or f"{urlsplit(page_url).path} at {viewport}"
    if evidence_name is not None:
        record_evidence(workspace, "screenshot", evidence_name, viewport, note)
    if trace_name is not None:
        record_evidence(workspace, "trace", trace_name, None, f"Trace of {note}")
    result: Result = {
        "ok": True,
        "summary": f"Saved {target} ({viewport}).",
        "path": str(target),
        "viewport": viewport,
        "evidence": evidence_name is not None,
    }
    if trace_name is not None:
        result["trace"] = trace_name
    return result


def wait_settle(workspace: Workspace, args: Args) -> Result:
    target = _current_page(workspace)
    seconds = args.number("timeout") or 10
    with open_page(workspace, "wait-settle") as page:
        page.goto(target)
        settle(page, seconds * 1000)
        final = page.url
    return {"ok": True, "summary": f"{final} is settled.", "url": final, "settled": True}


def _save_log(workspace: Workspace, stem: str, suffix: str, text: str, note: str) -> str:
    name = unused_name(workspace, stem, suffix)
    path = workspace.evidence / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    record_evidence(workspace, "log", name, None, note)
    return name


def _browser_entries(workspace: Workspace, args: Args, kind: str) -> Result:
    console, network = read_browser_log(workspace)
    entries = console if kind == "console" else network
    tail = args.number("tail") or DEFAULT_TAIL
    shown = entries[-tail:]
    result: Result = {
        "ok": True,
        "dry_run": args.flag("dry_run"),
        "summary": f"{len(shown)} of {len(entries)} {kind} entries.",
        "entries": shown,
    }
    if args.flag("save") and not args.flag("dry_run"):
        result["path"] = _save_log(
            workspace, kind, ".json", jsonv.dump(shown) + "\n", f"Browser {kind} log excerpt"
        )
    return result


def console(workspace: Workspace, args: Args) -> Result:
    return _browser_entries(workspace, args, "console")


def network_log(workspace: Workspace, args: Args) -> Result:
    return _browser_entries(workspace, args, "network")


def server_log(workspace: Workspace, args: Args) -> Result:
    if not workspace.server_log.exists():
        raise CtlError("The app has not written a log yet: it was never started.", invoke("reset"))
    tail = args.number("tail") or DEFAULT_TAIL
    lines = workspace.server_log.read_text(encoding="utf-8", errors="replace").splitlines()[-tail:]
    result: Result = {
        "ok": True,
        "dry_run": args.flag("dry_run"),
        "summary": f"Last {len(lines)} lines of the app log.",
        "lines": list(lines),
    }
    if args.flag("save") and not args.flag("dry_run"):
        result["path"] = _save_log(
            workspace, "server-log", ".txt", "\n".join(lines) + "\n", "App log excerpt"
        )
    return result


def cleanup(workspace: Workspace, args: Args) -> Result:
    running = server.read_server(workspace)
    would: list[str] = []
    if running is not None and server.alive(running.pid):
        would.append(f"stop the app (pid {running.pid})")
    if workspace.home.exists():
        would.append(f"delete {workspace.home}")
    if args.flag("dry_run"):
        return dry_run("cleanup would stop the app and delete its working files.", would)
    server.stop(workspace)
    shutil.rmtree(workspace.home, ignore_errors=True)
    return {
        "ok": True,
        "summary": "Stopped the app and removed its working files. .evidence/ is untouched.",
        "removed": list(would),
    }
