import io
import json
import socket
from collections.abc import Callable, Generator
from pathlib import Path

import pytest

from devdriver import jsonv
from devicedesk_ctl import main
from devicedesk_ctl.commands import COMMANDS, state_diff
from devicedesk_ctl.diagnose import diagnose_browser_failure
from devicedesk_ctl.output import INVOCATION

type Ctl = Callable[..., tuple[int, dict[str, jsonv.JSON]]]

SHA = "feedc0de1234"
HALL_DESKS = 10
SQUARE_ROOM_DESKS = 7
ALL_DESKS = HALL_DESKS + SQUARE_ROOM_DESKS
UNREACHABLE = "http://127.0.0.1:1"


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def runner(home: Path, evidence: Path, port: int | None) -> Ctl:
    def run(*argv: str, plain: bool = False) -> tuple[int, dict[str, jsonv.JSON]]:
        shared = ["--home", str(home), "--evidence", str(evidence)]
        if port is not None:
            shared += ["--url", f"http://127.0.0.1:{port}"]
        out = io.StringIO()
        code = main([*argv, *shared], out)
        text = out.getvalue()
        return code, {} if plain else jsonv.obj(jsonv.parse(text))

    return run


@pytest.fixture
def idle(tmp_path: Path) -> Ctl:
    return runner(tmp_path / "home", tmp_path / "evidence", 1)


@pytest.fixture
def live(tmp_path: Path) -> Generator[Ctl]:
    port = free_port()
    run = runner(tmp_path / "home", tmp_path / "evidence", port)
    code, started = run("serve", "--port", str(port), "--sha", SHA)
    assert code == 0, started
    yield run
    run("cleanup")


def manifest_of(tmp_path: Path) -> list[dict[str, jsonv.JSON]]:
    manifest = jsonv.obj(jsonv.parse((tmp_path / "evidence" / "manifest.json").read_text()))
    return [jsonv.obj(item) for item in jsonv.arr(manifest["items"])]


def test_a_missing_system_library_is_named_with_the_apt_command_a_human_must_run() -> None:
    problem = diagnose_browser_failure(
        "BrowserType.launch: Target page, context or browser has been closed\n"
        "chrome-headless-shell: error while loading shared libraries: "
        "libnspr4.so: cannot open shared object file: No such file or directory"
    )
    assert problem.kind == "missing_libraries"
    assert problem.libraries == ("libnspr4.so",)
    assert problem.next_command == "sudo apt-get install -y libnspr4"
    assert "libnspr4.so" in problem.message
    assert "ask a human" in problem.message


def test_every_missing_library_in_playwrights_report_is_listed_once() -> None:
    problem = diagnose_browser_failure(
        "Host system is missing dependencies to run browsers.\n"
        "Missing libraries:\n    libnss3.so\n    libnspr4.so\n    libasound.so.2\n    libnss3.so\n"
    )
    assert problem.libraries == ("libnss3.so", "libnspr4.so", "libasound.so.2")
    assert problem.next_command == "sudo apt-get install -y libnss3 libnspr4 libasound2t64"


def test_a_library_with_no_known_package_points_at_playwrights_own_installer() -> None:
    problem = diagnose_browser_failure(
        "error while loading shared libraries: libmystery.so.3: cannot open shared object file"
    )
    assert problem.next_command == "sudo uv run playwright install-deps chromium"
    assert "libmystery.so.3" in problem.message


def test_a_browser_that_was_never_installed_says_how_to_install_it() -> None:
    problem = diagnose_browser_failure(
        "BrowserType.launch: Executable doesn't exist at /x/chrome\n"
        "Looks like Playwright was just installed. Please run: playwright install"
    )
    assert problem.kind == "missing_browser"
    assert problem.next_command == "uv run playwright install chromium"


def test_a_state_diff_lists_only_the_spaces_that_changed() -> None:
    free = jsonv.parse('{"spaces": [{"id": "a1-d1", "state": "free", "owner": null}]}')
    taken = jsonv.parse(
        '{"spaces": [{"id": "a1-d1", "state": "taken",'
        ' "owner": {"initials": "RK", "name": "Rafi K"}}]}'
    )
    expected = jsonv.parse(
        '[{"id": "a1-d1", "before": {"state": "free", "owner": null},'
        ' "after": {"state": "taken", "owner": {"initials": "RK", "name": "Rafi K"}}}]'
    )
    assert state_diff(free, free) == []
    assert state_diff(free, taken) == expected


@pytest.mark.parametrize("name", [command.name for command in COMMANDS])
def test_every_subcommand_has_help(name: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([name, "--help"]) == 0
    assert name in capsys.readouterr().out


def test_the_top_level_help_lists_every_subcommand(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--help"]) == 0
    printed = capsys.readouterr().out
    assert all(command.name in printed for command in COMMANDS)


def test_the_required_commands_exist() -> None:
    names = {command.name for command in COMMANDS}
    required = [
        "doctor",
        "seed",
        "reset",
        "login",
        "goto",
        "state",
        "snapshot",
        "screenshot",
        "wait-settle",
    ]
    required += ["console", "network-log", "server-log", "cleanup"]
    assert names >= set(required)


DRY_RUN_ARGUMENTS = {
    "serve": [],
    "seed": ["--scenario", "empty"],
    "reset": [],
    "login": ["--as", "member"],
    "goto": ["floor-plan"],
    "state": [],
    "screenshot": ["hall.png"],
    "cleanup": [],
}


def test_every_command_that_writes_has_a_dry_run_case() -> None:
    assert {command.name for command in COMMANDS if command.writes} == set(DRY_RUN_ARGUMENTS)


@pytest.mark.parametrize("name", sorted(DRY_RUN_ARGUMENTS))
def test_dry_run_says_what_would_happen_and_changes_nothing(
    name: str, live: Ctl, tmp_path: Path
) -> None:
    before = sorted(path.name for path in (tmp_path / "home").iterdir())
    code, result = live(name, *DRY_RUN_ARGUMENTS[name], "--dry-run")
    assert code == 0, result
    assert result["dry_run"] is True
    assert jsonv.arr(result["would"])
    assert sorted(path.name for path in (tmp_path / "home").iterdir()) == before
    assert not (tmp_path / "evidence").exists()
    assert live("doctor")[0] == 0


ERROR_CASES = {
    "a State request before signing in": ["state"],
    "an unknown scenario": ["seed", "--scenario", "nope"],
    "a reset with no app of ours running": ["reset"],
    "the server log with no app of ours running": ["server-log"],
    "no command at all": [],
    "an unknown page": ["goto", "nowhere"],
    "a screenshot path outside the Evidence folder": ["screenshot", "../../escape.png"],
    "an app that isn't there": ["login", "--as", "member", "--url", UNREACHABLE],
    "a doctor check of an app that isn't there": ["doctor", "--url", UNREACHABLE],
}


@pytest.mark.parametrize("argv", ERROR_CASES.values(), ids=ERROR_CASES.keys())
def test_every_error_names_the_next_command_to_run(argv: list[str], idle: Ctl) -> None:
    code, result = idle(*argv)
    assert code == 1
    assert result["ok"] is False
    assert jsonv.text(result["error"])
    assert jsonv.text(result["next"]).startswith(INVOCATION)


def test_going_to_a_page_while_signed_out_says_to_log_in(live: Ctl) -> None:
    code, result = live("goto", "floor-plan")
    assert code == 1
    assert jsonv.text(result["next"]) == f"{INVOCATION} login --as member"


def test_output_is_json_unless_a_person_asks(live: Ctl) -> None:
    code, result = live("doctor")
    assert code == 0
    assert result["ok"] is True


def test_human_output_is_plain_text(
    tmp_path: Path, live: Ctl, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        main(["doctor", "--human", "--home", str(tmp_path / "home"), "--evidence", str(tmp_path)])
        == 0
    )
    printed = capsys.readouterr().out
    assert printed.startswith("OK")
    with pytest.raises(json.JSONDecodeError):
        json.loads(printed)


def test_human_errors_show_the_next_command(
    idle: Ctl, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["state", "--human", "--home", str(tmp_path / "home"), "--url", UNREACHABLE]) == 1
    printed = capsys.readouterr().out
    assert printed.startswith("Error:")
    assert f"Next: {INVOCATION}" in printed


def test_doctor_reports_the_running_apps_git_sha_and_a_working_chromium(live: Ctl) -> None:
    code, result = live("doctor")
    assert code == 0
    assert result["sha"] == SHA
    checks = jsonv.obj(result["checks"])
    assert jsonv.obj(checks["browser"])["ok"] is True
    assert jsonv.obj(checks["test_login"])["on"] is True
    assert checks["app_matches_checkout"] is False


def test_login_as_each_kind_of_identity_remembers_who_signed_in(live: Ctl) -> None:
    assert live("login", "--as", "admin")[1]["email"] == "admin@devicedesk.test"
    assert live("login", "--as", "rk@example.com")[1]["email"] == "rk@example.com"
    code, member = live("login", "--as", "member")
    assert code == 0
    assert "member" in jsonv.text(member["email"])


def test_state_returns_every_space_and_lands_in_the_evidence_manifest(
    live: Ctl, tmp_path: Path
) -> None:
    live("login", "--as", "member")
    code, result = live("state", "--date", "2026-12-06", "--note", "all free")
    assert code == 0
    spaces = [jsonv.obj(space) for space in jsonv.arr(result["spaces"])]
    assert sum(space["kind"] == "desk" for space in spaces) == ALL_DESKS
    assert "smoke-d1" not in {jsonv.text(space["id"]) for space in spaces}
    saved = jsonv.obj(jsonv.parse((tmp_path / "evidence" / jsonv.text(result["path"])).read_text()))
    assert saved["date"] == result["date"]
    assert manifest_of(tmp_path) == [
        {"kind": "state", "path": result["path"], "viewport": None, "note": "all free"}
    ]


def test_state_compared_with_an_earlier_state_writes_a_state_diff(
    live: Ctl, tmp_path: Path
) -> None:
    live("login", "--as", "member")
    first = live("state")[1]
    code, second = live("state", "--diff", jsonv.text(first["path"]))
    assert code == 0
    assert second["changes"] == []
    kinds = [item["kind"] for item in manifest_of(tmp_path)]
    assert kinds == ["state", "state", "state-diff"]


def test_screenshots_at_both_sizes_are_saved_and_listed(live: Ctl, tmp_path: Path) -> None:
    live("login", "--as", "member")
    assert live("goto", "floor-plan", "--area", "hall")[0] == 0
    assert live("screenshot", "hall-desktop.png", "--viewport", "desktop")[0] == 0
    assert (
        live("screenshot", "hall-phone.png", "--viewport", "phone", "--note", "Hall on a phone")[0]
        == 0
    )
    assert (tmp_path / "evidence" / "hall-desktop.png").stat().st_size > 0
    assert (tmp_path / "evidence" / "hall-phone.png").stat().st_size > 0
    items = manifest_of(tmp_path)
    assert [(item["kind"], item["path"], item["viewport"]) for item in items] == [
        ("screenshot", "hall-desktop.png", "desktop"),
        ("screenshot", "hall-phone.png", "phone"),
    ]
    assert items[1]["note"] == "Hall on a phone"


def test_a_second_screenshot_to_the_same_path_replaces_its_manifest_entry(
    live: Ctl, tmp_path: Path
) -> None:
    live("login", "--as", "member")
    live("screenshot", "again.png")
    live("screenshot", "again.png", "--viewport", "phone")
    assert [(item["path"], item["viewport"]) for item in manifest_of(tmp_path)] == [
        ("again.png", "phone")
    ]


def test_goto_opens_the_page_for_the_date_asked_for(live: Ctl) -> None:
    live("login", "--as", "member")
    code, result = live("goto", "floor-plan", "--area", "hall", "--date", "2026-12-06")
    assert code == 0
    assert result["path"] == "/areas/hall?date=2026-12-06"
    assert result["status"] == 200


def test_goto_a_page_that_does_not_exist_yet_says_so(live: Ctl) -> None:
    live("login", "--as", "member")
    code, result = live("goto", "my-bookings")
    assert code == 1
    assert "404" in jsonv.text(result["error"])
    assert jsonv.text(result["next"]).startswith(INVOCATION)


def test_snapshot_wait_settle_and_the_browser_logs_work_on_the_current_page(live: Ctl) -> None:
    live("login", "--as", "member")
    live("goto", "floor-plan", "--area", "hall")
    assert "Desk 1" in jsonv.text(live("snapshot")[1]["snapshot"])
    assert live("wait-settle")[1]["settled"] is True
    requests = jsonv.arr(live("network-log")[1]["entries"])
    assert any("/areas/hall" in jsonv.text(jsonv.obj(entry)["url"]) for entry in requests)
    assert live("console")[0] == 0


def test_server_log_tails_the_apps_own_output(live: Ctl) -> None:
    live("login", "--as", "member")
    code, result = live("server-log", "--tail", "5")
    assert code == 0
    lines = jsonv.strings(result["lines"])
    assert 0 < len(lines) <= 5


def test_reset_restarts_the_app_on_the_same_address(live: Ctl) -> None:
    before = jsonv.obj(live("doctor")[1]["checks"])
    code, result = live("reset")
    assert code == 0
    assert result["sha"] == SHA
    assert (
        jsonv.obj(jsonv.obj(live("doctor")[1]["checks"])["app"])["url"]
        == jsonv.obj(before["app"])["url"]
    )


def test_seeding_the_empty_scenario_resets_and_reports_it(live: Ctl) -> None:
    code, result = live("seed", "--scenario", "empty")
    assert code == 0
    assert result["scenario"] == "empty"
    assert live("doctor")[0] == 0


def test_cleanup_stops_the_app_and_keeps_the_evidence(live: Ctl, tmp_path: Path) -> None:
    live("login", "--as", "member")
    live("state")
    code, result = live("cleanup")
    assert code == 0
    assert result["stopped_app"] is True
    assert not (tmp_path / "home").exists()
    assert (tmp_path / "evidence" / "manifest.json").is_file()
    assert live("doctor")[0] == 1
