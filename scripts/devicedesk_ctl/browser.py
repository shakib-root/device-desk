import re
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import (
    Browser,
    BrowserContext,
    ConsoleMessage,
    Page,
    Playwright,
    Request,
    Response,
    sync_playwright,
)
from playwright.sync_api import Error as PlaywrightError

from devdriver import jsonv
from devicedesk_ctl.contract import CtlError, invoke
from devicedesk_ctl.workspace import Workspace, read_json, write_json

VIEWPORTS = {"desktop": (1280, 800), "phone": (390, 844)}
SETTLE_MILLISECONDS = 10_000
LOG_LIMIT = 1000
APT_PACKAGES = (
    "libnss3 libnspr4 libatk1.0-0t64 libatk-bridge2.0-0t64 libcups2t64 libdrm2 "
    "libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 "
    "libpango-1.0-0 libcairo2 libasound2t64"
)
INSTALL_BROWSER = "uv run playwright install chromium"
INSTALL_LIBRARIES = f"sudo apt-get install -y {APT_PACKAGES}"
MISSING_LIBRARY = re.compile(r"error while loading shared libraries: (\S+?):")


def launch_failure(text: str) -> CtlError:
    if "Executable doesn't exist" in text:
        return CtlError("Playwright's Chromium isn't installed.", INSTALL_BROWSER)
    libraries = sorted(set(MISSING_LIBRARY.findall(text)))
    if libraries or "missing dependencies" in text.lower():
        named = f" ({', '.join(libraries)})" if libraries else ""
        return CtlError(
            f"Chromium can't start: system libraries are missing{named}. Agents can't install "
            "system packages, so a human must run the next command (or "
            "'sudo env PATH=$PATH uv run playwright install-deps chromium').",
            INSTALL_LIBRARIES,
        )
    first_line = next((line for line in text.splitlines() if line.strip()), "no detail")
    return CtlError(f"Chromium failed to start: {first_line.strip()}", INSTALL_BROWSER)


def launch(playwright: Playwright) -> Browser:
    try:
        return playwright.chromium.launch()
    except PlaywrightError as error:
        raise launch_failure(str(error)) from error


def chromium_version() -> str:
    with sync_playwright() as playwright:
        browser = launch(playwright)
        version = browser.version
        browser.close()
    return version


class Capture:
    def __init__(self, command: str) -> None:
        self.command = command
        self.console: list[jsonv.JSON] = []
        self.network: list[jsonv.JSON] = []

    def watch(self, page: Page) -> None:
        page.on("console", self._console)
        page.on("pageerror", self._page_error)
        page.on("response", self._response)
        page.on("requestfailed", self._request_failed)

    def _console(self, message: ConsoleMessage) -> None:
        self.console.append(
            {
                "command": self.command,
                "type": message.type,
                "text": message.text,
                "location": message.location.get("url", ""),
            }
        )

    def _page_error(self, error: PlaywrightError) -> None:
        self.console.append(
            {"command": self.command, "type": "pageerror", "text": str(error), "location": ""}
        )

    def _response(self, response: Response) -> None:
        self.network.append(
            {
                "command": self.command,
                "method": response.request.method,
                "url": response.url,
                "status": response.status,
                "resource_type": response.request.resource_type,
            }
        )

    def _request_failed(self, request: Request) -> None:
        self.network.append(
            {
                "command": self.command,
                "method": request.method,
                "url": request.url,
                "status": None,
                "resource_type": request.resource_type,
                "failure": request.failure or "failed",
            }
        )


def read_browser_log(workspace: Workspace) -> tuple[list[jsonv.JSON], list[jsonv.JSON]]:
    if not workspace.browser_log_file.exists():
        return [], []
    try:
        record = jsonv.obj(read_json(workspace.browser_log_file))
        return jsonv.arr(record.get("console")), jsonv.arr(record.get("network"))
    except TypeError, ValueError:
        return [], []


def _append_log(workspace: Workspace, capture: Capture) -> None:
    console, network = read_browser_log(workspace)
    write_json(
        workspace.browser_log_file,
        {
            "console": [*console, *capture.console][-LOG_LIMIT:],
            "network": [*network, *capture.network][-LOG_LIMIT:],
        },
    )


@contextmanager
def open_page(
    workspace: Workspace, command: str, viewport: str = "desktop", trace_to: Path | None = None
) -> Generator[Page]:
    width, height = VIEWPORTS[viewport]
    capture = Capture(command)
    with sync_playwright() as playwright:
        browser = launch(playwright)
        try:
            context: BrowserContext = browser.new_context(
                viewport={"width": width, "height": height},
                storage_state=workspace.session_file if workspace.session_file.exists() else None,
            )
            if trace_to is not None:
                context.tracing.start(screenshots=True, snapshots=True)
            page = context.new_page()
            capture.watch(page)
            try:
                yield page
            finally:
                _append_log(workspace, capture)
                if trace_to is not None:
                    trace_to.parent.mkdir(parents=True, exist_ok=True)
                    context.tracing.stop(path=trace_to)
                if workspace.session_file.exists():
                    context.storage_state(path=workspace.session_file)
        finally:
            browser.close()


def settle(page: Page, timeout_milliseconds: int = SETTLE_MILLISECONDS) -> None:
    try:
        page.wait_for_load_state("networkidle", timeout=timeout_milliseconds)
    except PlaywrightError as error:
        raise CtlError(
            f"The page didn't settle within {timeout_milliseconds} ms: {error}",
            invoke("network-log", "--tail", "20"),
        ) from error
