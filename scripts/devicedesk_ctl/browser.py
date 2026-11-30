import datetime as dt
import json
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import cast

from playwright.sync_api import (
    APIRequestContext,
    ConsoleMessage,
    Page,
    Playwright,
    Request,
    Response,
    StorageState,
    sync_playwright,
)
from playwright.sync_api import Error as PlaywrightError

from devdriver import jsonv
from devicedesk_ctl.diagnose import diagnose_browser_failure
from devicedesk_ctl.output import CtlError, ctl
from devicedesk_ctl.workspace import Viewport, Workspace, read_json, write_json

VIEWPORTS: dict[Viewport, tuple[int, int]] = {"desktop": (1280, 800), "phone": (390, 844)}
SETTLE_TIMEOUT_MS = 10_000
HTMX_BUSY = "document.querySelector('.htmx-request, .htmx-settling, .htmx-swapping') === null"


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def _append(path: Path, entry: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_entries(path: Path) -> list[jsonv.JSON]:
    if not path.is_file():
        return []
    return [jsonv.parse(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def stored_path(workspace: Workspace) -> str | None:
    if not workspace.session_file.is_file():
        return None
    value = jsonv.obj(read_json(workspace.session_file)).get("path")
    return value if isinstance(value, str) else None


def has_login(workspace: Workspace) -> bool:
    if not workspace.session_file.is_file():
        return False
    storage = jsonv.obj(read_json(workspace.session_file)).get("storage")
    if not isinstance(storage, dict):
        return False
    cookies = storage.get("cookies")
    return isinstance(cookies, list) and len(cookies) > 0


def _stored_storage(workspace: Workspace) -> StorageState | None:
    if not has_login(workspace):
        return None
    storage = jsonv.obj(read_json(workspace.session_file)).get("storage")
    return cast("StorageState", storage)


def save_session(workspace: Workspace, storage: StorageState | None, path: str | None) -> None:
    previous = (
        jsonv.obj(read_json(workspace.session_file)) if workspace.session_file.is_file() else {}
    )
    write_json(
        workspace.session_file,
        {
            "storage": cast("jsonv.JSON", storage)
            if storage is not None
            else previous.get("storage"),
            "path": path if path is not None else previous.get("path"),
        },
    )


def unreachable(workspace: Workspace, error: PlaywrightError) -> CtlError | None:
    text = str(error)
    if "ERR_CONNECTION_REFUSED" in text or "ECONNREFUSED" in text or "ERR_EMPTY_RESPONSE" in text:
        return CtlError(
            f"Can't reach the app at {workspace.url}. Start it, or point at the one that is "
            "running with --url.",
            ctl("serve"),
        )
    return None


def _watch(workspace: Workspace, page: Page) -> None:
    def on_console(message: ConsoleMessage) -> None:
        _append(
            workspace.console_log,
            {"time": _now(), "type": message.type, "text": message.text, "page": page.url},
        )

    def on_page_error(error: PlaywrightError) -> None:
        _append(
            workspace.console_log,
            {"time": _now(), "type": "pageerror", "text": str(error), "page": page.url},
        )

    def on_response(response: Response) -> None:
        _append(
            workspace.network_log,
            {
                "time": _now(),
                "method": response.request.method,
                "url": response.url,
                "status": response.status,
            },
        )

    def on_failed(request: Request) -> None:
        _append(
            workspace.network_log,
            {
                "time": _now(),
                "method": request.method,
                "url": request.url,
                "status": None,
                "failure": request.failure,
            },
        )

    page.on("console", on_console)
    page.on("pageerror", on_page_error)
    page.on("response", on_response)
    page.on("requestfailed", on_failed)


@contextmanager
def open_page(
    workspace: Workspace, viewport: Viewport = "desktop", fresh: bool = False
) -> Generator[Page]:
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except PlaywrightError as error:
            problem = diagnose_browser_failure(str(error))
            raise CtlError(problem.message, problem.next_command) from error
        width, height = VIEWPORTS[viewport]
        context = browser.new_context(
            viewport={"width": width, "height": height},
            storage_state=None if fresh else _stored_storage(workspace),
            base_url=workspace.url,
        )
        page = context.new_page()
        _watch(workspace, page)
        try:
            yield page
        finally:
            parsed = (
                page.url.removeprefix(workspace.url) if page.url.startswith(workspace.url) else None
            )
            storage = context.storage_state()
            browser.close()
            save_session(workspace, storage, parsed or None)


@contextmanager
def api_session(workspace: Workspace, playwright: Playwright) -> Generator[APIRequestContext]:
    context = playwright.request.new_context(
        base_url=workspace.url, storage_state=_stored_storage(workspace)
    )
    try:
        yield context
    finally:
        context.dispose()


def get_json(workspace: Workspace, path: str) -> tuple[int, jsonv.JSON]:
    with sync_playwright() as playwright, api_session(workspace, playwright) as api:
        response = api.get(path)
        body = response.text()
        status = response.status
    try:
        return status, jsonv.parse(body)
    except ValueError:
        return status, body


def wait_for_settle(page: Page) -> None:
    page.wait_for_load_state("networkidle", timeout=SETTLE_TIMEOUT_MS)
    page.wait_for_function(HTMX_BUSY, timeout=SETTLE_TIMEOUT_MS)
