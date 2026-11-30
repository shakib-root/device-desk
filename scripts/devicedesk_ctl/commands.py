import argparse
import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from typing import NoReturn, cast

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from devdriver import jsonv
from devdriver.jsonv import JSON
from devicedesk_ctl import browser, server
from devicedesk_ctl.diagnose import diagnose_browser_failure
from devicedesk_ctl.output import CtlError, Result, ctl
from devicedesk_ctl.scenarios import SCENARIOS, scenario_names
from devicedesk_ctl.workspace import (
    Viewport,
    Workspace,
    evidence_path,
    read_json,
    record_evidence,
    unused_name,
    write_json,
)

PAGES = ("floor-plan", "my-bookings", "admin")
AREA_PATHS = {"overview": "/", "meeting-rooms": "/meeting-rooms"}
DEFAULT_TAIL = 50
SIGNED_OUT_PREFIX = "/login"


@dataclass(frozen=True, slots=True)
class Context:
    workspace: Workspace
    dry_run: bool


type Run = Callable[[Context, argparse.Namespace], Result]
type Configure = Callable[[argparse.ArgumentParser], None]


@dataclass(frozen=True, slots=True)
class Command:
    name: str
    help: str
    writes: bool
    configure: Configure
    run: Run


def _text(args: argparse.Namespace, name: str, default: str = "") -> str:
    value = cast("object", getattr(args, name, None))
    return value if isinstance(value, str) else default


def _number(args: argparse.Namespace, name: str, default: int) -> int:
    value = cast("object", getattr(args, name, None))
    return value if isinstance(value, int) else default


def _would(steps: list[str]) -> Result:
    return {"ok": True, "dry_run": True, "would": cast("JSON", steps)}


def _viewport(args: argparse.Namespace) -> Viewport:
    return "phone" if _text(args, "viewport", "desktop") == "phone" else "desktop"


def _no_arguments(parser: argparse.ArgumentParser) -> None:
    del parser


def raise_for(workspace: Workspace, error: PlaywrightError) -> NoReturn:
    friendly = browser.unreachable(workspace, error)
    if friendly is not None:
        raise friendly from error
    first_line = next((line for line in str(error).splitlines() if line.strip()), "no message")
    raise CtlError(f"The browser failed: {first_line.strip()}", ctl("doctor")) from error


def browser_check() -> Result:
    with sync_playwright() as playwright:
        try:
            launched = playwright.chromium.launch()
        except PlaywrightError as error:
            problem = diagnose_browser_failure(str(error))
            return {
                "ok": False,
                "kind": problem.kind,
                "message": problem.message,
                "next": problem.next_command,
                "libraries": cast("JSON", list(problem.libraries)),
                "apt_packages": cast("JSON", list(problem.apt_packages)),
            }
        version = launched.version
        launched.close()
    return {"ok": True, "chromium": version}


def doctor(ctx: Context, args: argparse.Namespace) -> Result:
    del args
    url = ctx.workspace.url
    app_sha = server.fetch_version(url)
    checkout = server.checkout_sha()
    app: Result = {"ok": app_sha is not None, "url": url, "sha": app_sha}
    if app_sha is None:
        app["message"] = f"Nothing answered at {url}/api/version."
    test_login_status = server.login_page_status(url) if app_sha is not None else None
    checks: Result = {
        "app": app,
        "test_login": {"on": test_login_status == 200, "status": test_login_status},
        "browser": browser_check(),
        "checkout_sha": checkout,
        "app_matches_checkout": app_sha == checkout,
    }
    browser_result = jsonv.obj(checks["browser"])
    if app_sha is None:
        raise CtlError(
            f"Can't reach the app at {url}. Start it, or pass --url for the one that is running.",
            ctl("serve"),
            {"checks": checks},
        )
    if browser_result.get("ok") is not True:
        raise CtlError(
            jsonv.text(browser_result.get("message")),
            jsonv.text(browser_result.get("next")),
            {"checks": checks},
        )
    return {"ok": True, "sha": app_sha, "url": url, "checks": checks}


def serve_configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--port", type=int, default=server.DEFAULT_PORT, help="Port to listen on")
    parser.add_argument("--sha", default=None, help="Git SHA to report (default: this checkout)")


def serve(ctx: Context, args: argparse.Namespace) -> Result:
    port = _number(args, "port", server.DEFAULT_PORT)
    sha = _text(args, "sha") or server.checkout_sha()
    if ctx.dry_run:
        return _would(
            [f"start the app on port {port} reporting SHA {sha}", "wait until it listens"]
        )
    existing = server.running_record(ctx.workspace)
    record = server.start(ctx.workspace, port, sha)
    return {
        "ok": True,
        "url": record.url,
        "pid": record.pid,
        "sha": record.sha,
        "already_running": existing is not None,
        "server_log": str(ctx.workspace.server_log),
    }


def _managed_server(workspace: Workspace) -> server.ServerRecord:
    record = server.running_record(workspace)
    if record is None:
        raise CtlError(
            "No app started by devicedesk-ctl is running, and only one it started can be reset.",
            ctl("serve"),
        )
    return record


def _restart_fresh(workspace: Workspace) -> server.ServerRecord:
    record = _managed_server(workspace)
    server.stop(workspace)
    server.delete_database(workspace)
    return server.start(workspace, record.port, record.sha)


def reset(ctx: Context, args: argparse.Namespace) -> Result:
    del args
    record = _managed_server(ctx.workspace)
    if ctx.dry_run:
        return _would(["stop the app", "delete its database", f"start it again on {record.url}"])
    fresh = _restart_fresh(ctx.workspace)
    return {"ok": True, "url": fresh.url, "sha": fresh.sha, "database": "empty"}


def seed_configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--scenario", required=True, help=f"One of: {', '.join(scenario_names())}")


def seed(ctx: Context, args: argparse.Namespace) -> Result:
    name = _text(args, "scenario")
    scenario = SCENARIOS.get(name)
    if scenario is None:
        raise CtlError(
            f"There is no scenario called '{name}'. Known: {', '.join(scenario_names())}.",
            ctl("seed", "--scenario", "empty"),
            {"scenarios": cast("JSON", scenario_names())},
        )
    if ctx.dry_run:
        return _would(
            [
                "reset the app to an empty database",
                *(f"run: {' '.join(step)}" for step in scenario.steps),
            ]
        )
    fresh = _restart_fresh(ctx.workspace)
    return {
        "ok": True,
        "scenario": scenario.name,
        "description": scenario.description,
        "url": fresh.url,
        "steps_run": len(scenario.steps),
    }


def login_configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--as", dest="who", required=True, help="member, admin, or an email address"
    )


def login(ctx: Context, args: argparse.Namespace) -> Result:
    who = _text(args, "who")
    if ctx.dry_run:
        return _would([f"sign in through /test-login?as={who}", "remember the session"])
    try:
        with browser.open_page(ctx.workspace, fresh=True) as page:
            response = page.goto(f"/test-login?as={who}")
            status = response.status if response is not None else 0
            if status == 404:
                raise CtlError(
                    "Test login is off on this server, so devicedesk-ctl can't sign in. Test "
                    "login only exists in development; start the local app with `serve`.",
                    ctl("serve"),
                )
            if status == 400:
                raise CtlError(
                    f"The app refused '{who}'. Use member, admin or an email address.",
                    ctl("login", "--as", "member"),
                )
            email = page.locator(".who-email").first.inner_text()
            name = page.locator(".who-email").first.get_attribute("title")
    except PlaywrightError as error:
        raise_for(ctx.workspace, error)
    return {"ok": True, "as": who, "email": email, "name": name}


def goto_configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("page", choices=PAGES, help="Where to go")
    parser.add_argument("--date", default=None, help="YYYY-MM-DD, in Asia/Dhaka")
    parser.add_argument(
        "--area",
        default=None,
        help="floor-plan only: an Area id such as hall, or meeting-rooms (default: overview)",
    )


def _goto_path(args: argparse.Namespace) -> str:
    page = _text(args, "page")
    area = _text(args, "area")
    if page == "my-bookings":
        path = "/my-bookings"
    elif page == "admin":
        path = "/admin"
    elif not area:
        path = "/"
    elif area in AREA_PATHS:
        path = AREA_PATHS[area]
    else:
        path = f"/areas/{area}"
    date = _text(args, "date")
    return f"{path}?date={date}" if date else path


def goto(ctx: Context, args: argparse.Namespace) -> Result:
    target = _goto_path(args)
    if ctx.dry_run:
        return _would([f"open {ctx.workspace.url}{target}", "remember it as the current page"])
    try:
        with browser.open_page(ctx.workspace) as page:
            response = page.goto(target)
            status = response.status if response is not None else 0
            final = page.url.removeprefix(ctx.workspace.url)
            title = page.title()
    except PlaywrightError as error:
        raise_for(ctx.workspace, error)
    if final.startswith(SIGNED_OUT_PREFIX):
        raise CtlError(
            "The app sent you to sign-in because nobody is signed in.",
            ctl("login", "--as", "member"),
        )
    if status >= 400:
        raise CtlError(
            f"{target} answered {status}. That page may not exist yet in this version of the app.",
            ctl("goto", "floor-plan"),
        )
    return {"ok": True, "path": final, "status": status, "title": title}


def state_configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--date", default=None, help="YYYY-MM-DD, in Asia/Dhaka (default: today)")
    parser.add_argument("--note", default="", help="Words for the Evidence manifest")
    parser.add_argument(
        "--diff", default=None, help="An earlier state file in the Evidence folder to compare with"
    )


def _spaces_by_id(state: JSON) -> dict[str, dict[str, JSON]]:
    spaces = jsonv.arr(jsonv.obj(state).get("spaces"))
    return {jsonv.text(jsonv.obj(space).get("id")): jsonv.obj(space) for space in spaces}


def _brief(space: dict[str, JSON] | None) -> JSON:
    if space is None:
        return None
    return {"state": space.get("state"), "owner": space.get("owner")}


def state_diff(before: JSON, after: JSON) -> list[JSON]:
    earlier = _spaces_by_id(before)
    later = _spaces_by_id(after)
    changes: list[JSON] = []
    for space_id in sorted(earlier.keys() | later.keys()):
        old = _brief(earlier.get(space_id))
        new = _brief(later.get(space_id))
        if old != new:
            changes.append({"id": space_id, "before": old, "after": new})
    return changes


def state(ctx: Context, args: argparse.Namespace) -> Result:
    date = _text(args, "date")
    note = _text(args, "note")
    diff_from = _text(args, "diff")
    path = f"/api/state?date={date}" if date else "/api/state"
    stem = f"state-{date}" if date else "state"
    if ctx.dry_run:
        return _would([f"GET {ctx.workspace.url}{path}", f"write {stem}.json under Evidence"])
    try:
        status, body = browser.get_json(ctx.workspace, path)
    except PlaywrightError as error:
        raise_for(ctx.workspace, error)
    if status == 401:
        raise CtlError(
            "Nobody is signed in, so the app won't give out State.", ctl("login", "--as", "member")
        )
    if status >= 400:
        raise CtlError(
            f"The State endpoint answered {status}: {body}. Check the date is YYYY-MM-DD.",
            ctl("state"),
        )
    before: JSON = None
    if diff_from:
        before = read_json(evidence_path(ctx.workspace, diff_from))
    name = unused_name(ctx.workspace, stem, ".json")
    write_json(evidence_path(ctx.workspace, name), body)
    record_evidence(ctx.workspace, "state", name, None, note or f"State for {date or 'today'}")
    result: Result = {
        "ok": True,
        "path": name,
        **jsonv.obj(body),
    }
    if before is not None:
        changes = state_diff(before, body)
        diff_name = unused_name(ctx.workspace, f"{stem}-diff", ".json")
        write_json(evidence_path(ctx.workspace, diff_name), {"changes": changes})
        record_evidence(
            ctx.workspace, "state-diff", diff_name, None, note or f"Changes since {diff_from}"
        )
        result["diff_path"] = diff_name
        result["changes"] = changes
    return result


def screenshot_configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("path", help="File name inside the Evidence folder, for example hall.png")
    parser.add_argument("--viewport", choices=("desktop", "phone"), default="desktop")
    parser.add_argument("--note", default="", help="Words for the Evidence manifest")


def screenshot(ctx: Context, args: argparse.Namespace) -> Result:
    relative = _text(args, "path")
    viewport = _viewport(args)
    target = evidence_path(ctx.workspace, relative)
    if ctx.dry_run:
        return _would([f"photograph the current page at the {viewport} size", f"write {target}"])
    try:
        with browser.open_page(ctx.workspace, viewport) as page:
            page.goto(browser.stored_path(ctx.workspace) or "/")
            target.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=target, full_page=True)
            shown = page.url.removeprefix(ctx.workspace.url)
    except PlaywrightError as error:
        raise_for(ctx.workspace, error)
    note = _text(args, "note") or f"{shown} at {viewport} size"
    record_evidence(ctx.workspace, "screenshot", relative, viewport, note)
    return {"ok": True, "path": relative, "viewport": viewport, "page": shown}


def snapshot(ctx: Context, args: argparse.Namespace) -> Result:
    del args
    try:
        with browser.open_page(ctx.workspace) as page:
            page.goto(browser.stored_path(ctx.workspace) or "/")
            tree = page.locator("body").aria_snapshot()
            shown = page.url.removeprefix(ctx.workspace.url)
    except PlaywrightError as error:
        raise_for(ctx.workspace, error)
    return {"ok": True, "page": shown, "snapshot": tree}


def wait_settle(ctx: Context, args: argparse.Namespace) -> Result:
    del args
    try:
        with browser.open_page(ctx.workspace) as page:
            page.goto(browser.stored_path(ctx.workspace) or "/")
            browser.wait_for_settle(page)
            shown = page.url.removeprefix(ctx.workspace.url)
    except PlaywrightError as error:
        raise_for(ctx.workspace, error)
    return {"ok": True, "settled": True, "page": shown}


def tail_configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--tail", type=int, default=DEFAULT_TAIL, help="How many recent lines")


def console(ctx: Context, args: argparse.Namespace) -> Result:
    entries = browser.read_entries(ctx.workspace.console_log)
    count = _number(args, "tail", DEFAULT_TAIL)
    return {"ok": True, "entries": entries[-count:] if count > 0 else []}


def network_log(ctx: Context, args: argparse.Namespace) -> Result:
    entries = browser.read_entries(ctx.workspace.network_log)
    count = _number(args, "tail", DEFAULT_TAIL)
    return {"ok": True, "entries": entries[-count:] if count > 0 else []}


def server_log(ctx: Context, args: argparse.Namespace) -> Result:
    if not ctx.workspace.server_log.is_file():
        raise CtlError(
            "There is no server log, because devicedesk-ctl hasn't started an app here. If the "
            "app runs elsewhere, read its own output.",
            ctl("serve"),
        )
    count = _number(args, "tail", DEFAULT_TAIL)
    return {"ok": True, "lines": cast("JSON", server.tail_lines(ctx.workspace.server_log, count))}


def cleanup(ctx: Context, args: argparse.Namespace) -> Result:
    del args
    if ctx.dry_run:
        return _would(
            [
                "stop the app that devicedesk-ctl started, if any",
                f"delete {ctx.workspace.home} (session, logs, database)",
                f"keep {ctx.workspace.evidence}",
            ]
        )
    stopped = server.stop(ctx.workspace)
    server.remove_home(ctx.workspace)
    return {
        "ok": True,
        "stopped_app": stopped,
        "removed": str(ctx.workspace.home),
        "kept_evidence": str(ctx.workspace.evidence),
        "at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
    }


COMMANDS: tuple[Command, ...] = (
    Command("doctor", "Check the app, test login, SHA and Chromium", False, _no_arguments, doctor),
    Command("serve", "Start the app locally with test login on", True, serve_configure, serve),
    Command("seed", "Reset the app and load a named scenario", True, seed_configure, seed),
    Command("reset", "Reset the app to an empty database", True, _no_arguments, reset),
    Command("login", "Sign in through test login", True, login_configure, login),
    Command("goto", "Open a page, as a user would", True, goto_configure, goto),
    Command("state", "Fetch every Space's State as JSON", True, state_configure, state),
    Command("snapshot", "Print the page's accessibility tree", False, _no_arguments, snapshot),
    Command(
        "screenshot",
        "Photograph the current page into Evidence",
        True,
        screenshot_configure,
        screenshot,
    ),
    Command("wait-settle", "Wait until the page stops loading", False, _no_arguments, wait_settle),
    Command("console", "Show browser console messages", False, tail_configure, console),
    Command("network-log", "Show the browser's requests", False, tail_configure, network_log),
    Command("server-log", "Show the app's own log", False, tail_configure, server_log),
    Command("cleanup", "Stop the app and delete session files", True, _no_arguments, cleanup),
)
