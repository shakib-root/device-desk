import re
from dataclasses import dataclass
from typing import Literal

APT_PACKAGES = {
    "libnss3": "libnss3",
    "libnssutil3": "libnss3",
    "libnspr4": "libnspr4",
    "libatk-1.0": "libatk1.0-0t64",
    "libatk-bridge-2.0": "libatk-bridge2.0-0t64",
    "libatspi": "libatspi2.0-0t64",
    "libcups": "libcups2t64",
    "libdrm": "libdrm2",
    "libxkbcommon": "libxkbcommon0",
    "libXcomposite": "libxcomposite1",
    "libXdamage": "libxdamage1",
    "libXfixes": "libxfixes3",
    "libXrandr": "libxrandr2",
    "libXext": "libxext6",
    "libX11": "libx11-6",
    "libxcb": "libxcb1",
    "libgbm": "libgbm1",
    "libasound": "libasound2t64",
    "libpango-1.0": "libpango-1.0-0",
    "libpangocairo-1.0": "libpangocairo-1.0-0",
    "libcairo": "libcairo2",
    "libglib-2.0": "libglib2.0-0t64",
    "libgobject-2.0": "libglib2.0-0t64",
    "libgio-2.0": "libglib2.0-0t64",
    "libdbus-1": "libdbus-1-3",
    "libexpat": "libexpat1",
    "libwayland-client": "libwayland-client0",
    "libfontconfig": "libfontconfig1",
    "libfreetype": "libfreetype6",
}
LIBRARY_PATTERN = re.compile(r"(lib[\w.+-]*?\.so(?:\.\d+)*)")
MISSING_LIBRARY_MARKERS = (
    "cannot open shared object file",
    "missing dependencies",
    "Missing libraries",
    "install-deps",
)
MISSING_BROWSER_MARKERS = ("Executable doesn't exist", "playwright install")
INSTALL_BROWSER = "uv run playwright install chromium"
INSTALL_DEPS = "sudo uv run playwright install-deps chromium"


@dataclass(frozen=True, slots=True)
class BrowserProblem:
    kind: Literal["missing_browser", "missing_libraries", "other"]
    message: str
    next_command: str
    libraries: tuple[str, ...] = ()
    apt_packages: tuple[str, ...] = ()


def diagnose_browser_failure(error_text: str) -> BrowserProblem:
    if any(marker in error_text for marker in MISSING_LIBRARY_MARKERS):
        return _missing_libraries(error_text)
    if any(marker in error_text for marker in MISSING_BROWSER_MARKERS):
        return BrowserProblem(
            kind="missing_browser",
            message=(
                "Playwright's Chromium is not installed. Install it (no system packages needed): "
                f"{INSTALL_BROWSER}"
            ),
            next_command=INSTALL_BROWSER,
        )
    first_line = next((line for line in error_text.splitlines() if line.strip()), "no message")
    return BrowserProblem(
        kind="other",
        message=f"Chromium would not start: {first_line.strip()}",
        next_command="uv run python scripts/devicedesk-ctl doctor --human",
    )


def _missing_libraries(error_text: str) -> BrowserProblem:
    libraries = tuple(dict.fromkeys(LIBRARY_PATTERN.findall(error_text)))
    packages = tuple(dict.fromkeys(_package_for(library) for library in libraries))
    known = tuple(package for package in packages if package)
    unknown = tuple(
        library for library, package in zip(libraries, packages, strict=True) if not package
    )
    command = f"sudo apt-get install -y {' '.join(known)}" if known else INSTALL_DEPS
    named = ", ".join(libraries) if libraries else "some system libraries"
    message = (
        f"Chromium can't start because the machine is missing {named}. Agents can't install "
        f"system packages: stop and ask a human to run `{command}`."
    )
    if unknown:
        message += (
            f" For {', '.join(unknown)} the package name isn't known here: "
            f"the human can run `{INSTALL_DEPS}` instead."
        )
    return BrowserProblem(
        kind="missing_libraries",
        message=message,
        next_command=command,
        libraries=libraries,
        apt_packages=known,
    )


def _package_for(library: str) -> str | None:
    stem = library.split(".so", maxsplit=1)[0]
    return APT_PACKAGES.get(stem)
