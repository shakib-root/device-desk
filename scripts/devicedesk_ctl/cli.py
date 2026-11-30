import argparse
import sys
from collections.abc import Sequence
from typing import NoReturn, TextIO, cast

from devicedesk_ctl.commands import COMMANDS, Command, Context
from devicedesk_ctl.output import CtlError, Result, ctl, emit
from devicedesk_ctl.workspace import resolve_workspace

PROGRAM = "devicedesk-ctl"


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        words = self.prog.split()[1:]
        raise CtlError(message, ctl(*words, "--help"))


def _add_common(parser: argparse.ArgumentParser, top_level: bool) -> None:
    default = None if top_level else argparse.SUPPRESS
    parser.add_argument(
        "--human",
        action="store_true",
        default=False if top_level else argparse.SUPPRESS,
        help="Print for a person instead of JSON",
    )
    parser.add_argument("--url", default=default, help="The app's address (default: the local app)")
    parser.add_argument("--home", default=default, help="Folder for session, logs and database")
    parser.add_argument("--evidence", default=default, help="Evidence folder (default: .evidence)")


def build_parser() -> argparse.ArgumentParser:
    parser = Parser(
        prog=PROGRAM,
        description=(
            "Drive and verify DeviceDesk through a browser. JSON by default. Every error says "
            "which command to run next."
        ),
    )
    _add_common(parser, top_level=True)
    subcommands = parser.add_subparsers(dest="command", parser_class=Parser, metavar="<command>")
    for command in COMMANDS:
        sub = subcommands.add_parser(command.name, help=command.help, description=command.help)
        _add_common(sub, top_level=False)
        if command.writes:
            sub.add_argument(
                "--dry-run",
                action="store_true",
                help="Say what would be done, and change nothing",
            )
        command.configure(sub)
    return parser


def _string(args: argparse.Namespace, name: str) -> str | None:
    value = cast("object", getattr(args, name, None))
    return value if isinstance(value, str) else None


def _flag(args: argparse.Namespace, name: str) -> bool:
    return cast("object", getattr(args, name, False)) is True


def _find(name: str) -> Command:
    return next(command for command in COMMANDS if command.name == name)


def run(argv: Sequence[str]) -> tuple[Result, bool]:
    human = "--human" in argv
    try:
        args = build_parser().parse_args(argv)
        human = _flag(args, "human")
        name = _string(args, "command")
        if name is None:
            raise CtlError("Say which command to run.", ctl("doctor"))
        workspace = resolve_workspace(
            _string(args, "home"), _string(args, "evidence"), _string(args, "url")
        )
        context = Context(workspace, dry_run=_flag(args, "dry_run"))
        return _find(name).run(context, args), human
    except CtlError as error:
        return error.to_result(), human


def main(argv: Sequence[str], out: TextIO | None = None) -> int:
    stream = sys.stdout if out is None else out
    if any(word in ("-h", "--help") for word in argv):
        try:
            build_parser().parse_args(argv)
        except SystemExit as stop:
            return stop.code if isinstance(stop.code, int) else 0
    result, human = run(argv)
    emit(result, human, stream)
    return 0 if result.get("ok") is True else 1
