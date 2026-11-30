import json
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal, cast

from playwright.sync_api import Browser, Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / ".evidence"
HOST = "127.0.0.1"
PORT = 8123
BASE = f"http://{HOST}:{PORT}"
VIEWPORTS = {"desktop": (1280, 800), "phone": (390, 844)}
SCHEMES: tuple[Literal["light", "dark"], ...] = ("light", "dark")
ACTORS = ("member", "admin")
PAGES = ("/", "/areas/hall", "/meeting-rooms")
MINIMUM_TARGET = 44

FIND_VIOLATIONS = """
(minimum) => {
  const selector = 'a, button, input:not([type=hidden]), select, [data-desk-id], [data-room-id]';
  const problems = [];
  for (const element of document.querySelectorAll(selector)) {
    const box = element.getBoundingClientRect();
    if (box.width === 0 && box.height === 0) continue;
    if (box.width < minimum || box.height < minimum) {
      const name = (element.textContent || element.getAttribute('aria-label') || '').trim();
      problems.push(
        `${element.tagName.toLowerCase()} "${name.slice(0, 30)}" is ` +
        `${Math.round(box.width)}x${Math.round(box.height)}`
      );
    }
  }
  if (document.documentElement.scrollWidth > window.innerWidth) {
    problems.push(
      `page scrolls sideways: ${document.documentElement.scrollWidth} > ${window.innerWidth}`
    );
  }
  return problems;
}
"""


@contextmanager
def running_server() -> Generator[None]:
    with tempfile.TemporaryDirectory() as directory:
        environment = {
            "PATH": "/usr/bin:/bin",
            "DEVICEDESK_ENV": "development",
            "DEVICEDESK_TEST_LOGIN": "1",
            "DEVICEDESK_DATABASE": str(Path(directory) / "devicedesk.sqlite3"),
            "DEVICEDESK_HOST": HOST,
            "DEVICEDESK_PORT": str(PORT),
        }
        server = subprocess.Popen(
            [str(Path(sys.executable).parent / "devicedesk")],
            env=environment,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            wait_for_port()
            yield
        finally:
            server.terminate()
            server.wait(timeout=10)


def wait_for_port() -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            socket.create_connection((HOST, PORT), timeout=0.5).close()
        except OSError:
            time.sleep(0.2)
        else:
            return
    raise SystemExit("The app did not start listening. Check that `uv run devicedesk` works.")


def sign_in(page: Page, actor: str) -> None:
    page.goto(f"{BASE}/test-login?as={actor}")


def violations_on(page: Page, path: str) -> list[str]:
    page.goto(f"{BASE}{path}")
    return cast(list[str], page.evaluate(FIND_VIOLATIONS, MINIMUM_TARGET))


def check_tap_targets_and_scroll(browser: Browser) -> list[str]:
    failures: list[str] = []
    for viewport, (width, height) in VIEWPORTS.items():
        for scheme in SCHEMES:
            for actor in ACTORS:
                context = browser.new_context(
                    viewport={"width": width, "height": height},
                    color_scheme=scheme,
                )
                page = context.new_page()
                sign_in(page, actor)
                for path in PAGES:
                    failures.extend(
                        f"{viewport} {scheme} {actor} {path}: {problem}"
                        for problem in violations_on(page, path)
                    )
                context.close()
            signed_out = browser.new_context(
                viewport={"width": width, "height": height}, color_scheme=scheme
            )
            failures.extend(
                f"{viewport} {scheme} signed out /login: {problem}"
                for problem in violations_on(signed_out.new_page(), "/login")
            )
            signed_out.close()
    return failures


def capture(browser: Browser) -> list[dict[str, str | None]]:
    EVIDENCE.mkdir(exist_ok=True)
    items: list[dict[str, str | None]] = []
    for viewport, (width, height) in VIEWPORTS.items():
        context = browser.new_context(viewport={"width": width, "height": height})
        page = context.new_page()
        sign_in(page, "member")
        for name, path in (("office-overview", "/"), ("hall", "/areas/hall")):
            page.goto(f"{BASE}{path}")
            file_name = f"{name}-{viewport}.png"
            page.screenshot(path=EVIDENCE / file_name, full_page=True)
            items.append(
                {
                    "kind": "screenshot",
                    "path": file_name,
                    "viewport": viewport,
                    "note": f"{name.replace('-', ' ').title()}, member, every Space free",
                }
            )
        if viewport == "desktop":
            state = page.request.get(f"{BASE}/api/state")
            (EVIDENCE / "state.json").write_text(
                json.dumps(state.json(), indent=2) + "\n", encoding="utf-8"
            )
            items.append(
                {
                    "kind": "state",
                    "path": "state.json",
                    "viewport": None,
                    "note": "State endpoint for today, every Space free, no Smoke-test Desk",
                }
            )
        context.close()
    return items


def main() -> int:
    with running_server(), sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        failures = check_tap_targets_and_scroll(browser)
        if failures:
            print("Tap target or scroll check failed:")
            for failure in failures:
                print(f"  {failure}")
            browser.close()
            return 1
        items = capture(browser)
        browser.close()
    (EVIDENCE / "manifest.json").write_text(
        json.dumps({"items": items}, indent=2) + "\n", encoding="utf-8"
    )
    print(
        "Tap targets are at least 44x44 and nothing scrolls sideways, as member and admin, "
        "desktop and phone, light and dark."
    )
    print(f"Evidence written to {EVIDENCE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
