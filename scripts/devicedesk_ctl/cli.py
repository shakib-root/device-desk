import argparse
import datetime as dt
import json
import re
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import NoReturn

from devdriver import jsonv
from devicedesk_ctl import commands
from devicedesk_ctl.contract import INVOCATION, Args, CtlError, Result, failure, invoke
from devicedesk_ctl.workspace import Workspace, workspace_from_environment

type Configure = Callable[[argparse.ArgumentParser], None]
type Run = Callable[[Workspace, Args], Result]

DESCRIPTION = (
    "Drive a running DeviceDesk the way a user would, and collect Evidence. "
    "Prints JSON by default; add --human for people."
)
DATE_EXAMPLE = invoke("goto", "floor-plan", "--date", "2026-12-01")
CLOCK_TIME = re.compile(r"\d{2}:\d{2}")


class CtlParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise CtlError(f"{message}.", f"{self.prog} --help")


def iso_date(text: str) -> str:
    try:
        return dt.date.fromisoformat(text).isoformat()
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"'{text}' isn't a date: write it as YYYY-MM-DD, for example 2026-12-01"
        ) from None


def clock_time(text: str) -> str:
    if CLOCK_TIME.fullmatch(text):
        try:
            return dt.time.fromisoformat(text).strftime("%H:%M")
        except ValueError:
            pass
    raise argparse.ArgumentTypeError(f"'{text}' isn't a time: write it as HH:MM, for example 10:30")


def positive_number(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value < 1:
        raise argparse.ArgumentTypeError(f"'{text}' isn't a whole number of at least 1")
    return value


def _url(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--url", help="the app to use instead of the one that reset started, e.g. http://host:8000"
    )


def _doctor(parser: argparse.ArgumentParser) -> None:
    _url(parser)


def _reset(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--port", type=positive_number, help="listen on this port (default: free)")


def _seed(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--scenario",
        required=True,
        help=f"which starting state to load: {', '.join(sorted(commands.SCENARIOS))}",
    )
    _reset(parser)


def _login(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--as",
        dest="as_who",
        required=True,
        help="member, admin or an email address",
    )
    _url(parser)


def _goto(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("page", choices=commands.PAGES, help="which page to open")
    parser.add_argument(
        "--area",
        choices=sorted(commands.AREA_PATHS),
        help="for floor-plan: which Floor Plan (default: overview)",
    )
    parser.add_argument("--date", type=iso_date, help="the date to show, YYYY-MM-DD")
    _url(parser)


def _book(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("kind", choices=("desk", "room"), help="what to book")
    parser.add_argument(
        "space_id",
        help="the Desk or Meeting Room id, e.g. a1-d3 or mr1 (the state command lists them)",
    )
    parser.add_argument("--date", type=iso_date, required=True, help="the day, YYYY-MM-DD")
    parser.add_argument(
        "--start", type=clock_time, help="rooms only: when the booking starts, HH:MM, e.g. 10:00"
    )
    parser.add_argument(
        "--end", type=clock_time, help="rooms only: when the booking ends, HH:MM, e.g. 11:30"
    )
    _url(parser)


def _cancel(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "booking_id",
        type=positive_number,
        help="the Booking id (goto my-bookings, or goto admin as an Admin, lists them)",
    )
    _url(parser)


def _block(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("kind", choices=("desk", "room", "office"), help="what to block")
    parser.add_argument(
        "space_id",
        nargs="?",
        help="the Desk or Meeting Room id, e.g. a1-d3 or mr1 (none for office)",
    )
    parser.add_argument(
        "--from", dest="from_date", type=iso_date, required=True, help="first day, YYYY-MM-DD"
    )
    parser.add_argument(
        "--to", dest="to_date", type=iso_date, required=True, help="last day, YYYY-MM-DD, included"
    )
    _url(parser)


def _lift(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "block_id",
        type=positive_number,
        help="the Block id (goto admin lists the active Blocks)",
    )
    _url(parser)


def _state(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--date", type=iso_date, help="the date to show, YYYY-MM-DD (default today)"
    )
    parser.add_argument("--diff", help="an earlier State file to compare with")
    parser.add_argument("--note", help="what this State shows, for the Evidence manifest")
    _url(parser)


def _screenshot(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "path",
        help="a name inside .evidence/, e.g. hall-desktop.png (feedback/... is written as given)",
    )
    parser.add_argument("--viewport", required=True, choices=("desktop", "phone"))
    parser.add_argument("--note", help="what this shows, for the Evidence manifest")
    parser.add_argument("--trace", action="store_true", help="also record a Playwright trace")


def _wait_settle(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--timeout", type=positive_number, default=10, help="seconds to wait (default 10)"
    )


def _log_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--tail", type=positive_number, default=commands.DEFAULT_TAIL, help="how many entries"
    )
    parser.add_argument("--save", action="store_true", help="also save the excerpt as Evidence")


def _nothing(parser: argparse.ArgumentParser) -> None:
    del parser


@dataclass(frozen=True, slots=True)
class Command:
    name: str
    summary: str
    writes: bool
    configure: Configure
    run: Run


COMMANDS = (
    Command(
        "doctor",
        "check Chromium and the running app, and report its git SHA",
        False,
        _doctor,
        commands.doctor,
    ),
    Command(
        "seed",
        "restart the app on a fresh database loaded with a scenario",
        True,
        _seed,
        commands.seed,
    ),
    Command("reset", "restart the app on an empty database", True, _reset, commands.reset),
    Command("login", "sign in through test login", True, _login, commands.login),
    Command("goto", "open floor-plan, my-bookings or admin", True, _goto, commands.goto),
    Command(
        "book",
        "book a Desk, or the Meeting Room, as the signed-in Member",
        True,
        _book,
        commands.book,
    ),
    Command(
        "cancel",
        "cancel one of your Bookings, or anyone's when signed in as an Admin",
        True,
        _cancel,
        commands.cancel,
    ),
    Command(
        "block",
        "as an Admin, Block a Desk, the Meeting Room or the whole Office for a range of dates",
        True,
        _block,
        commands.block,
    ),
    Command("lift", "as an Admin, lift an active Block", True, _lift, commands.lift),
    Command("state", "print the State of every Space as JSON", True, _state, commands.state),
    Command(
        "snapshot",
        "print the accessibility tree of the open page",
        False,
        _nothing,
        commands.snapshot,
    ),
    Command(
        "screenshot", "save a screenshot of the open page", True, _screenshot, commands.screenshot
    ),
    Command(
        "wait-settle",
        "wait until the open page has stopped loading",
        False,
        _wait_settle,
        commands.wait_settle,
    ),
    Command("console", "print the browser console messages", True, _log_options, commands.console),
    Command(
        "network-log",
        "print the browser's network requests",
        True,
        _log_options,
        commands.network_log,
    ),
    Command(
        "server-log", "print the end of the app's log", True, _log_options, commands.server_log
    ),
    Command(
        "cleanup",
        "stop the app and delete devicedesk-ctl's working files",
        True,
        _nothing,
        commands.cleanup,
    ),
)
WRITING_COMMANDS = tuple(command.name for command in COMMANDS if command.writes)


def build_parser() -> CtlParser:
    parser = CtlParser(prog=INVOCATION, description=DESCRIPTION)
    subcommands = parser.add_subparsers(dest="command", required=True, parser_class=CtlParser)
    for command in COMMANDS:
        sub = subcommands.add_parser(
            command.name, help=command.summary, description=command.summary
        )
        sub.add_argument("--human", action="store_true", help="print for people instead of JSON")
        if command.writes:
            sub.add_argument(
                "--dry-run", action="store_true", help="say what would happen and change nothing"
            )
        command.configure(sub)
    return parser


def render_human(result: Result) -> str:
    summary = jsonv.text(result.get("summary"))
    failed = result.get("ok") is False
    lines = [f"Error: {summary}"] if failed else [summary]
    skipped = {"ok", "summary", "error", "next"}
    for key, value in result.items():
        if key not in skipped:
            lines.extend(_human_lines(key, value, 0))
    if failed:
        lines.append(f"Next: {jsonv.text(result.get('next'))}")
    return "\n".join(lines)


def _human_lines(key: str, value: jsonv.JSON, depth: int) -> list[str]:
    pad = "  " * depth
    if isinstance(value, dict):
        lines = [f"{pad}{key}:"]
        for inner_key, inner in value.items():
            lines.extend(_human_lines(inner_key, inner, depth + 1))
        return lines
    if isinstance(value, list):
        lines = [f"{pad}{key}:"]
        for item in value:
            if isinstance(item, dict | list):
                lines.append(f"{pad}  - {json.dumps(item, ensure_ascii=False)}")
            else:
                lines.append(f"{pad}  - {item}")
        return lines
    return [f"{pad}{key}: {value}"]


def render(result: Result, human: bool) -> str:
    if human:
        return render_human(result)
    return json.dumps(result, indent=2, ensure_ascii=False)


def run(argv: Sequence[str], workspace: Workspace | None = None) -> int:
    human = "--human" in argv
    try:
        try:
            namespace = build_parser().parse_args(list(argv))
        except SystemExit as stop:
            return stop.code if isinstance(stop.code, int) else 0
        values = vars(namespace)
        chosen = next(command for command in COMMANDS if command.name == values["command"])
        result = chosen.run(workspace or workspace_from_environment(), Args(values))
    except CtlError as error:
        result = failure(error)
    except Exception as error:
        result = failure(CtlError(f"Unexpected {type(error).__name__}: {error}", invoke("doctor")))
    print(render(result, human))
    return 0 if result.get("ok") is True else 1


def main(argv: Sequence[str] | None = None) -> int:
    return run(sys.argv[1:] if argv is None else argv)
