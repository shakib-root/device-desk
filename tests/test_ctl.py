import dataclasses
import datetime as dt
import hashlib
import json
import sqlite3
import struct
import subprocess
import sys
from collections.abc import Generator
from contextlib import closing
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from devdriver import jsonv
from devicedesk_ctl import browser, cli, commands, server
from devicedesk_ctl.cli import COMMANDS, WRITING_COMMANDS
from devicedesk_ctl.contract import INVOCATION, CtlError, Result
from devicedesk_ctl.state_diff import diff_states
from devicedesk_ctl.workspace import Workspace, record_evidence, workspace_from_environment

REPO = Path(__file__).resolve().parent.parent
ALL_COMMANDS = [
    "doctor",
    "seed",
    "reset",
    "login",
    "goto",
    "book",
    "cancel",
    "block",
    "lift",
    "state",
    "snapshot",
    "screenshot",
    "wait-settle",
    "console",
    "network-log",
    "server-log",
    "cleanup",
]
WRITES = {
    "seed",
    "reset",
    "login",
    "goto",
    "book",
    "cancel",
    "block",
    "lift",
    "state",
    "screenshot",
    "console",
    "network-log",
    "server-log",
    "cleanup",
}
SIGN_IN_NEXT = f"{INVOCATION} login --as member"


DHAKA = ZoneInfo("Asia/Dhaka")
EN_DASH = chr(0x2013)
FRIDAY = 4
SATURDAY = 5


def work_day_ahead(days: int = 1) -> str:
    date = dt.datetime.now(DHAKA).date() + dt.timedelta(days=days)
    while date.weekday() in {FRIDAY, SATURDAY}:
        date += dt.timedelta(days=1)
    return date.isoformat()


def next_friday() -> str:
    date = dt.datetime.now(DHAKA).date()
    while date.weekday() != FRIDAY:
        date += dt.timedelta(days=1)
    return date.isoformat()


def chromium_ready() -> bool:
    try:
        browser.chromium_version()
    except CtlError:
        return False
    return True


needs_chromium = pytest.mark.skipif(
    not chromium_ready(), reason="Playwright's Chromium can't start here: run devicedesk-ctl doctor"
)


def dead_pid() -> int:
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait()
    return process.pid


def result_of(capsys: pytest.CaptureFixture[str]) -> Result:
    return jsonv.obj(jsonv.parse(capsys.readouterr().out))


def call(
    capsys: pytest.CaptureFixture[str], workspace: Workspace, *argv: str
) -> tuple[int, Result]:
    code = cli.run(list(argv), workspace)
    return code, result_of(capsys)


def workspace_in(tmp_path: Path) -> Workspace:
    return Workspace(home=tmp_path / "home", evidence=tmp_path / "evidence", root=REPO)


@pytest.fixture
def empty(tmp_path: Path) -> Workspace:
    return workspace_in(tmp_path)


@pytest.fixture
def idle(tmp_path: Path) -> Workspace:
    workspace = workspace_in(tmp_path)
    server.write_json(
        workspace.server_file,
        {"pid": dead_pid(), "port": 1, "url": "http://127.0.0.1:1", "git_sha": "unknown"},
    )
    return workspace


@pytest.fixture(scope="module")
def live_base(tmp_path_factory: pytest.TempPathFactory) -> Generator[Workspace]:
    root = tmp_path_factory.mktemp("live")
    workspace = workspace_in(root)
    server.start(workspace, None)
    yield workspace
    server.stop(workspace)


@pytest.fixture
def live(live_base: Workspace, tmp_path: Path) -> Workspace:
    live_base.session_file.unlink(missing_ok=True)
    live_base.page_file.unlink(missing_ok=True)
    live_base.browser_log_file.unlink(missing_ok=True)
    return dataclasses.replace(live_base, evidence=tmp_path / "evidence")


@pytest.fixture
def signed_in(live: Workspace, capsys: pytest.CaptureFixture[str]) -> Workspace:
    code, _ = call(capsys, live, "login", "--as", "member")
    assert code == 0
    return live


def manifest_items(workspace: Workspace) -> list[dict[str, jsonv.JSON]]:
    raw = jsonv.parse(workspace.manifest_file.read_text(encoding="utf-8"))
    return [jsonv.obj(item) for item in jsonv.arr(jsonv.obj(raw).get("items"))]


def png_width(path: Path) -> int:
    header = path.read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">I", header[16:20])[0]


def fingerprint(workspace: Workspace) -> dict[str, tuple[str, int]]:
    found: dict[str, tuple[str, int]] = {}
    for base in (workspace.home, workspace.evidence):
        if not base.exists():
            continue
        for path in sorted(base.rglob("*")):
            if path.is_file() and path.name != "server.log":
                stat = path.stat()
                digest = (
                    hashlib.sha256(path.read_bytes()).hexdigest() if stat.st_size < 10**7 else ""
                )
                found[str(path)] = (digest, stat.st_mtime_ns)
    return found


def test_the_command_list_matches_the_ticket() -> None:
    assert [command.name for command in COMMANDS] == ALL_COMMANDS
    assert set(WRITING_COMMANDS) == WRITES


def test_top_level_help_lists_every_command(
    capsys: pytest.CaptureFixture[str], empty: Workspace
) -> None:
    assert cli.run(["--help"], empty) == 0
    out = capsys.readouterr().out
    assert all(name in out for name in ALL_COMMANDS)


@pytest.mark.parametrize("name", ALL_COMMANDS)
def test_every_subcommand_has_help(
    name: str, capsys: pytest.CaptureFixture[str], empty: Workspace
) -> None:
    assert cli.run([name, "--help"], empty) == 0
    out = capsys.readouterr().out
    assert f"{INVOCATION} {name}" in out
    assert "--human" in out
    assert ("--dry-run" in out) is (name in WRITES)


def test_output_is_json_by_default_and_text_with_human(
    capsys: pytest.CaptureFixture[str], idle: Workspace
) -> None:
    code, as_json = call(capsys, idle, "server-log")
    assert code == 1
    assert as_json["ok"] is False
    assert cli.run(["server-log", "--human"], idle) == 1
    text = capsys.readouterr().out
    assert text.startswith("Error: ")
    assert f"Next: {as_json['next']}" in text
    with pytest.raises(ValueError, match=r"Expecting|Extra data"):
        jsonv.parse(text)


def test_human_output_shows_what_a_command_found(
    capsys: pytest.CaptureFixture[str], signed_in: Workspace
) -> None:
    assert cli.run(["state", "--dry-run", "--human"], signed_in) == 0
    text = capsys.readouterr().out
    assert text.startswith("State for ")
    assert "spaces:" in text


ERROR_CASES = [
    pytest.param(["doctor", "--bogus"], "idle", id="an unknown option"),
    pytest.param([], "idle", id="no command at all"),
    pytest.param(["fly"], "idle", id="an unknown command"),
    pytest.param(["goto", "floor-plan", "--date", "tomorrow"], "idle", id="a date that isn't one"),
    pytest.param(["goto", "lobby"], "idle", id="a page that doesn't exist"),
    pytest.param(["seed", "--scenario", "nope"], "idle", id="an unknown scenario"),
    pytest.param(["seed"], "idle", id="a seed without a scenario"),
    pytest.param(["screenshot", "a.png"], "idle", id="a screenshot without a viewport"),
    pytest.param(["login", "--as", "member"], "empty", id="a login before any app is running"),
    pytest.param(["goto", "floor-plan"], "empty", id="a goto before any app is running"),
    pytest.param(["state"], "empty", id="a state request before any app is running"),
    pytest.param(["server-log"], "empty", id="a server log before the app ever started"),
    pytest.param(["login", "--as", "member"], "idle", id="a login when the app is down"),
    pytest.param(["state"], "idle", id="a state request when the app is down"),
    pytest.param(
        ["goto", "floor-plan", "--area", "hall"], "idle", id="a goto when the app is down"
    ),
    pytest.param(
        ["screenshot", "a.png", "--viewport", "phone"], "idle", id="a screenshot with no page open"
    ),
    pytest.param(["snapshot"], "idle", id="a snapshot with no page open"),
    pytest.param(["wait-settle"], "idle", id="a wait-settle with no page open"),
    pytest.param(
        ["screenshot", "../a.png", "--viewport", "phone"], "idle", id="a path that escapes"
    ),
    pytest.param(
        ["screenshot", "a.jpg", "--viewport", "phone"], "idle", id="a screenshot that isn't a png"
    ),
    pytest.param(["state", "--diff", "missing.json"], "idle", id="a missing diff file"),
    pytest.param(["book", "desk", "a1-d1"], "idle", id="a booking without a date"),
    pytest.param(["book", "desk", "--date", "2026-12-01"], "idle", id="a booking without a desk"),
    pytest.param(
        ["book", "desk", "a1-d1", "--date", "tomorrow"], "idle", id="a booking on a bad date"
    ),
    pytest.param(["book", "room", "mr1", "--date", "2026-12-01"], "idle", id="a room booking"),
    pytest.param(["cancel"], "idle", id="a cancel without a booking id"),
    pytest.param(["cancel", "first"], "idle", id="a cancel with an id that isn't a number"),
    pytest.param(["cancel", "1"], "empty", id="a cancel with no app"),
    pytest.param(["cancel", "1"], "idle", id="a cancel when the app is down"),
    pytest.param(["cancel", "1", "--dry-run"], "idle", id="a dry-run cancel when the app is down"),
    pytest.param(
        ["book", "desk", "a1-d1", "--date", "2026-12-01"], "empty", id="a booking with no app"
    ),
    pytest.param(
        ["book", "desk", "a1-d1", "--date", "2026-12-01"],
        "idle",
        id="a booking when the app is down",
    ),
    pytest.param(
        ["book", "desk", "a1-d1", "--date", "2026-12-01", "--dry-run"],
        "idle",
        id="a dry-run booking when the app is down",
    ),
]


@pytest.mark.parametrize(("argv", "which"), ERROR_CASES)
def test_every_error_names_the_next_command(
    argv: list[str],
    which: str,
    request: pytest.FixtureRequest,
    capsys: pytest.CaptureFixture[str],
) -> None:
    workspace: Workspace = request.getfixturevalue(which)
    if argv[:1] == ["screenshot"] and "--viewport" in argv:
        workspace.home.mkdir(parents=True, exist_ok=True)
    code, result = call(capsys, workspace, *argv)
    assert code != 0
    assert result["ok"] is False
    assert jsonv.text(result["error"])
    assert jsonv.text(result["next"]).startswith((INVOCATION, "uv ", "sudo "))


def test_an_unexpected_failure_still_names_the_next_command(
    capsys: pytest.CaptureFixture[str], empty: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(*_: object) -> Result:
        raise RuntimeError("boom")

    broken = dataclasses.replace(COMMANDS[0], run=explode)
    monkeypatch.setattr(cli, "COMMANDS", (broken, *COMMANDS[1:]))
    code, result = call(capsys, empty, "doctor")
    assert code == 1
    assert "boom" in jsonv.text(result["error"])
    assert result["next"] == f"{INVOCATION} doctor"


def test_a_missing_diff_file_says_to_capture_a_state(
    capsys: pytest.CaptureFixture[str], signed_in: Workspace
) -> None:
    code, result = call(capsys, signed_in, "state", "--diff", "missing.json")
    assert code == 1
    assert "missing.json" in jsonv.text(result["error"])
    assert result["next"] == f"{INVOCATION} state"


def test_an_unparseable_diff_file_says_to_capture_a_state(
    capsys: pytest.CaptureFixture[str], signed_in: Workspace, tmp_path: Path
) -> None:
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    code, result = call(capsys, signed_in, "state", "--diff", str(broken))
    assert code == 1
    assert result["next"] == f"{INVOCATION} state"


def test_a_diff_file_that_is_not_a_state_says_to_capture_one(
    capsys: pytest.CaptureFixture[str], signed_in: Workspace, tmp_path: Path
) -> None:
    other = tmp_path / "other.json"
    other.write_text('{"hello": 1}', encoding="utf-8")
    code, result = call(capsys, signed_in, "state", "--diff", str(other))
    assert code == 1
    assert result["next"] == f"{INVOCATION} state"


def test_a_state_request_before_signing_in_says_to_log_in(
    capsys: pytest.CaptureFixture[str], live: Workspace
) -> None:
    code, result = call(capsys, live, "state")
    assert code == 1
    assert "aren't signed in" in jsonv.text(result["error"])
    assert result["next"] == SIGN_IN_NEXT


def test_login_refuses_an_identity_test_login_does_not_know(
    capsys: pytest.CaptureFixture[str], live: Workspace
) -> None:
    code, result = call(capsys, live, "login", "--as", "nobody at all")
    assert code == 1
    assert result["next"] == SIGN_IN_NEXT


def test_dry_run_changes_nothing(live: Workspace, capsys: pytest.CaptureFixture[str]) -> None:
    call(capsys, live, "login", "--as", "member")
    live.page_file.write_text('{"url": "http://127.0.0.1:1/"}', encoding="utf-8")
    live.evidence.mkdir(parents=True, exist_ok=True)
    before = fingerprint(live)
    pid_before = live.server_file.read_text(encoding="utf-8")
    attempts = {
        "seed": ["seed", "--scenario", "empty"],
        "reset": ["reset"],
        "login": ["login", "--as", "admin"],
        "goto": ["goto", "floor-plan"],
        "book": ["book", "desk", "a1-d1", "--date", work_day_ahead()],
        "state": ["state"],
        "screenshot": ["screenshot", "x.png", "--viewport", "phone", "--trace"],
        "console": ["console", "--save"],
        "network-log": ["network-log", "--save"],
        "server-log": ["server-log", "--save"],
        "cleanup": ["cleanup"],
    }
    assert set(attempts) == WRITES - {"cancel", "block", "lift"}
    for name, argv in attempts.items():
        code, result = call(capsys, live, *argv, "--dry-run")
        assert code == 0, name
        assert result["ok"] is True, name
        assert result["dry_run"] is True, name
    assert fingerprint(live) == before
    assert live.server_file.read_text(encoding="utf-8") == pid_before
    assert server.running_git_sha(live_url(live))


def live_url(workspace: Workspace) -> str:
    info = server.read_server(workspace)
    assert info is not None
    return info.url


def test_a_real_reset_replaces_the_app_and_the_database(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = workspace_in(tmp_path)
    try:
        code, first = call(capsys, workspace, "reset")
        assert code == 0
        database = workspace.database
        assert database.exists()
        with closing(sqlite3.connect(database)) as connection:
            connection.execute("CREATE TABLE reset_marker (id INTEGER)")
            connection.commit()
        server_before = workspace.server_file.read_text(encoding="utf-8")
        code, second = call(capsys, workspace, "reset")
        assert code == 0
        assert first["pid"] != second["pid"]
        assert server_before != workspace.server_file.read_text(encoding="utf-8")
        with closing(sqlite3.connect(database)) as connection:
            markers = connection.execute(
                "SELECT name FROM sqlite_master WHERE name = 'reset_marker'"
            ).fetchall()
        assert markers == []
    finally:
        server.stop(workspace)


def test_seed_loads_a_scenario_on_a_fresh_app(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = workspace_in(tmp_path)
    try:
        code, seeded = call(capsys, workspace, "seed", "--scenario", "empty")
        assert code == 0
        assert seeded["scenario"] == "empty"
        call(capsys, workspace, "login", "--as", "member")
        code, state = call(capsys, workspace, "state")
        assert code == 0
        spaces = jsonv.arr(jsonv.obj(state["state"])["spaces"])
        assert {jsonv.text(jsonv.obj(space)["state"]) for space in spaces} == {"free"}
    finally:
        server.stop(workspace)


def test_cleanup_stops_the_app_and_keeps_the_evidence(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = workspace_in(tmp_path)
    call(capsys, workspace, "reset")
    info = server.read_server(workspace)
    assert info is not None
    call(capsys, workspace, "login", "--as", "member")
    call(capsys, workspace, "state")
    kept = fingerprint(dataclasses.replace(workspace, home=tmp_path / "nowhere"))
    code, result = call(capsys, workspace, "cleanup")
    assert code == 0
    assert result["ok"] is True
    assert not workspace.home.exists()
    assert not server.alive(info.pid)
    assert fingerprint(dataclasses.replace(workspace, home=tmp_path / "nowhere")) == kept
    assert kept


def test_doctor_reports_the_running_apps_git_sha(
    capsys: pytest.CaptureFixture[str], live: Workspace
) -> None:
    _, result = call(capsys, live, "doctor")
    status, body = server.get(f"{live_url(live)}/api/version")
    served = jsonv.text(jsonv.obj(jsonv.parse(body))["git_sha"])
    checks = {jsonv.text(jsonv.obj(c)["name"]): jsonv.obj(c) for c in jsonv.arr(result["checks"])}
    assert status == 200
    assert served != "unknown"
    assert result["git_sha"] == served
    assert checks["app"]["ok"] is True
    assert set(checks) == {"chromium", "app"}


def test_doctor_without_an_app_says_to_start_one(
    capsys: pytest.CaptureFixture[str], empty: Workspace
) -> None:
    code, result = call(capsys, empty, "doctor")
    assert code == 1
    assert result["git_sha"] is None
    assert result["next"] == f"{INVOCATION} reset"


def test_doctor_without_chromium_libraries_names_them_and_the_apt_command(
    capsys: pytest.CaptureFixture[str], live: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    def cannot_launch() -> str:
        raise browser.launch_failure(
            "browserType.launch: Target page, context or browser has been closed\n"
            "/home/u/chrome: error while loading shared libraries: libnspr4.so: cannot open"
        )

    monkeypatch.setattr(commands, "chromium_version", cannot_launch)
    code, result = call(capsys, live, "doctor")
    checks = {jsonv.text(jsonv.obj(c)["name"]): jsonv.obj(c) for c in jsonv.arr(result["checks"])}
    assert code == 1
    assert checks["app"]["ok"] is True
    assert checks["chromium"]["ok"] is False
    assert "libnspr4.so" in jsonv.text(checks["chromium"]["detail"])
    assert jsonv.text(result["next"]).startswith("sudo apt-get install -y ")
    assert result["next"] == browser.INSTALL_LIBRARIES


def test_doctor_checks_the_app_before_the_browser(
    capsys: pytest.CaptureFixture[str], empty: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    def cannot_launch() -> str:
        raise CtlError("Playwright's Chromium isn't installed.", browser.INSTALL_BROWSER)

    monkeypatch.setattr(commands, "chromium_version", cannot_launch)
    code, result = call(capsys, empty, "doctor")
    names = [jsonv.text(jsonv.obj(c)["name"]) for c in jsonv.arr(result["checks"])]
    assert code == 1
    assert names == ["app", "chromium"]
    assert result["next"] == f"{INVOCATION} reset"


def test_doctor_names_missing_system_libraries_and_the_apt_command() -> None:
    error = browser.launch_failure(
        "browserType.launch: Target page, context or browser has been closed\n"
        "/home/u/chrome: error while loading shared libraries: libnspr4.so: cannot open"
    )
    assert "libnspr4.so" in error.message
    assert error.next_command.startswith("sudo apt-get install -y ")
    assert "libnss3" in error.next_command


def test_doctor_names_the_install_command_when_chromium_is_missing() -> None:
    error = browser.launch_failure("Executable doesn't exist at /x/chrome\nrun playwright install")
    assert error.next_command == "uv run playwright install chromium"


def test_state_is_the_json_of_every_space_and_lands_in_the_manifest(
    capsys: pytest.CaptureFixture[str], signed_in: Workspace
) -> None:
    code, result = call(capsys, signed_in, "state", "--date", "2026-12-01", "--note", "all free")
    assert code == 0
    payload = jsonv.obj(result["state"])
    assert payload["date"] == "2026-12-01"
    assert len(jsonv.arr(payload["spaces"])) == 18
    assert result["path"] == "state-2026-12-01.json"
    saved = jsonv.parse((signed_in.evidence / "state-2026-12-01.json").read_text(encoding="utf-8"))
    assert saved == payload
    assert manifest_items(signed_in) == [
        {"kind": "state", "path": "state-2026-12-01.json", "viewport": None, "note": "all free"}
    ]


def test_state_diff_records_what_changed(
    capsys: pytest.CaptureFixture[str], signed_in: Workspace, tmp_path: Path
) -> None:
    call(capsys, signed_in, "state", "--date", "2026-12-01")
    original = signed_in.evidence / "state-2026-12-01.json"
    earlier = jsonv.obj(jsonv.parse(original.read_text(encoding="utf-8")))
    first = jsonv.obj(jsonv.arr(earlier["spaces"])[0])
    first["state"] = "taken"
    earlier_file = tmp_path / "earlier.json"
    earlier_file.write_text(json.dumps(earlier), encoding="utf-8")
    code, result = call(
        capsys, signed_in, "state", "--date", "2026-12-01", "--diff", str(earlier_file)
    )
    assert code == 0
    changed = jsonv.arr(jsonv.obj(result["diff"])["changed"])
    assert [jsonv.obj(entry)["id"] for entry in changed] == [first["id"]]
    kinds = {jsonv.text(item["kind"]) for item in manifest_items(signed_in)}
    assert kinds == {"state", "state-diff"}
    assert result["diff_path"] == "state-diff-2026-12-01.json"


def test_two_states_of_one_date_do_not_overwrite_each_other(
    capsys: pytest.CaptureFixture[str], signed_in: Workspace
) -> None:
    call(capsys, signed_in, "state", "--date", "2026-12-01")
    _, second = call(capsys, signed_in, "state", "--date", "2026-12-01")
    assert second["path"] == "state-2026-12-01-2.json"
    assert len(manifest_items(signed_in)) == 2


def test_server_log_returns_the_tail_and_can_be_saved_as_evidence(
    capsys: pytest.CaptureFixture[str], signed_in: Workspace
) -> None:
    call(capsys, signed_in, "state")
    code, result = call(capsys, signed_in, "server-log", "--tail", "2", "--save")
    assert code == 0
    assert len(jsonv.arr(result["lines"])) <= 2
    assert [item["kind"] for item in manifest_items(signed_in)] == ["state", "log"]
    assert (signed_in.evidence / jsonv.text(result["path"])).is_file()


def test_empty_browser_logs_can_be_read_and_saved(
    capsys: pytest.CaptureFixture[str], live: Workspace
) -> None:
    for name in ("console", "network-log"):
        code, result = call(capsys, live, name, "--save")
        assert code == 0
        assert result["entries"] == []
    assert [item["kind"] for item in manifest_items(live)] == ["log", "log"]


def test_the_manifest_replaces_an_entry_for_the_same_file(empty: Workspace) -> None:
    record_evidence(empty, "screenshot", "a.png", "desktop", "first")
    record_evidence(empty, "screenshot", "a.png", "desktop", "second")
    record_evidence(empty, "trace", "t.zip", None, "trace")
    assert manifest_items(empty) == [
        {"kind": "screenshot", "path": "a.png", "viewport": "desktop", "note": "second"},
        {"kind": "trace", "path": "t.zip", "viewport": None, "note": "trace"},
    ]


def test_the_default_workspace_is_inside_the_repository() -> None:
    workspace = workspace_from_environment({})
    assert workspace.evidence == REPO / ".evidence"
    assert workspace.home == REPO / ".devicedesk-ctl"
    overridden = workspace_from_environment(
        {"DEVICEDESK_CTL_HOME": "/h", "DEVICEDESK_CTL_EVIDENCE": "/e"}
    )
    assert (overridden.home, overridden.evidence) == (Path("/h"), Path("/e"))


def test_diff_states_reports_changed_added_and_removed_spaces() -> None:
    before: jsonv.JSON = {
        "date": "2026-12-01",
        "spaces": [{"id": "a", "state": "free"}, {"id": "b", "state": "free"}],
    }
    after: jsonv.JSON = {
        "date": "2026-12-02",
        "spaces": [{"id": "a", "state": "mine"}, {"id": "c", "state": "free"}],
    }
    diff = diff_states(before, after)
    assert diff["changed"] == [
        {"id": "a", "before": {"id": "a", "state": "free"}, "after": {"id": "a", "state": "mine"}}
    ]
    assert diff["added"] == [{"id": "c", "state": "free"}]
    assert diff["removed"] == [{"id": "b", "state": "free"}]
    assert (diff["before_date"], diff["after_date"]) == ("2026-12-01", "2026-12-02")


@needs_chromium
def test_goto_the_floor_plan_opens_the_page_and_remembers_it(
    capsys: pytest.CaptureFixture[str], signed_in: Workspace
) -> None:
    code, result = call(
        capsys, signed_in, "goto", "floor-plan", "--area", "hall", "--date", "2026-12-01"
    )
    assert code == 0
    assert str(result["url"]).endswith("/areas/hall?date=2026-12-01")
    assert result["status"] == 200
    assert "Hall" in jsonv.text(result["title"])


@needs_chromium
def test_goto_before_signing_in_says_to_log_in(
    capsys: pytest.CaptureFixture[str], live: Workspace
) -> None:
    code, result = call(capsys, live, "goto", "floor-plan")
    assert code == 1
    assert result["next"] == SIGN_IN_NEXT


@needs_chromium
def test_goto_admin_as_a_member_says_only_admins_can_and_how_to_sign_in_as_one(
    capsys: pytest.CaptureFixture[str], signed_in: Workspace
) -> None:
    code, result = call(capsys, signed_in, "goto", "admin")
    assert code == 1
    assert "Only Admins" in jsonv.text(result["error"])
    assert result["next"] == f"{INVOCATION} login --as admin"


@needs_chromium
def test_screenshots_at_both_viewports_land_in_evidence_and_the_manifest(
    capsys: pytest.CaptureFixture[str], signed_in: Workspace
) -> None:
    call(capsys, signed_in, "goto", "floor-plan", "--area", "hall")
    for viewport in ("desktop", "phone"):
        code, _ = call(
            capsys, signed_in, "screenshot", f"hall-{viewport}.png", "--viewport", viewport
        )
        assert code == 0
    assert png_width(signed_in.evidence / "hall-desktop.png") == 1280
    assert png_width(signed_in.evidence / "hall-phone.png") == 390
    assert [
        (item["kind"], item["path"], item["viewport"]) for item in manifest_items(signed_in)
    ] == [
        ("screenshot", "hall-desktop.png", "desktop"),
        ("screenshot", "hall-phone.png", "phone"),
    ]


@needs_chromium
def test_a_screenshot_can_carry_a_trace(
    capsys: pytest.CaptureFixture[str], signed_in: Workspace
) -> None:
    call(capsys, signed_in, "goto", "floor-plan")
    code, result = call(
        capsys, signed_in, "screenshot", "home.png", "--viewport", "desktop", "--trace"
    )
    assert code == 0
    assert (signed_in.evidence / jsonv.text(result["trace"])).stat().st_size > 0
    kinds = {jsonv.text(item["kind"]) for item in manifest_items(signed_in)}
    assert kinds == {"screenshot", "trace"}


@needs_chromium
def test_snapshot_reads_what_a_person_would_see(
    capsys: pytest.CaptureFixture[str], signed_in: Workspace
) -> None:
    call(capsys, signed_in, "goto", "floor-plan", "--area", "hall")
    code, result = call(capsys, signed_in, "snapshot")
    assert code == 0
    assert "Hall, Desk 3, free" in jsonv.text(result["snapshot"])


@needs_chromium
def test_wait_settle_console_and_network_log_after_browsing(
    capsys: pytest.CaptureFixture[str], signed_in: Workspace
) -> None:
    call(capsys, signed_in, "goto", "floor-plan")
    code, settled = call(capsys, signed_in, "wait-settle")
    assert code == 0
    assert settled["settled"] is True
    code, network = call(capsys, signed_in, "network-log")
    assert code == 0
    urls = [jsonv.text(jsonv.obj(entry)["url"]) for entry in jsonv.arr(network["entries"])]
    assert any(url.endswith("/static/devicedesk.css") for url in urls)
    code, console = call(capsys, signed_in, "console")
    assert code == 0
    assert console["entries"] == []


@pytest.fixture
def fresh_app(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Generator[Workspace]:
    workspace = workspace_in(tmp_path)
    code, _ = call(capsys, workspace, "reset")
    assert code == 0
    yield workspace
    server.stop(workspace)


def desk_states(
    capsys: pytest.CaptureFixture[str], workspace: Workspace, date: str
) -> dict[str, dict[str, jsonv.JSON]]:
    code, result = call(capsys, workspace, "state", "--date", date)
    assert code == 0
    spaces = jsonv.arr(jsonv.obj(result["state"])["spaces"])
    return {jsonv.text(jsonv.obj(space)["id"]): jsonv.obj(space) for space in spaces}


@needs_chromium
def test_booking_a_desk_makes_it_mine_for_me_and_taken_for_others(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "rahim.khan@example.com")
    code, booked = call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", date)
    assert code == 0
    assert booked["ok"] is True
    assert f"/areas/hall?date={date}" in jsonv.text(booked["url"])
    assert "Hall, Desk 3, mine" in jsonv.text(booked["summary"])
    assert desk_states(capsys, fresh_app, date)["a1-d3"]["state"] == "mine"
    call(capsys, fresh_app, "login", "--as", "sara.jahan@example.com")
    taken = desk_states(capsys, fresh_app, date)["a1-d3"]
    assert taken["state"] == "taken"
    assert taken["owner"] == {"initials": "RA", "name": "rahim.khan"}


@needs_chromium
def test_booking_leaves_the_booked_page_open_for_a_screenshot(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    call(capsys, fresh_app, "login", "--as", "member")
    call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", work_day_ahead())
    code, shot = call(capsys, fresh_app, "screenshot", "after.png", "--viewport", "phone")
    assert code == 0
    assert Path(jsonv.text(shot["path"])).is_file()
    code, tree = call(capsys, fresh_app, "snapshot")
    assert code == 0
    assert "Hall, Desk 3, mine" in jsonv.text(tree["snapshot"])


@needs_chromium
def test_booking_a_taken_desk_is_an_error_that_says_what_to_do_next(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "rahim.khan@example.com")
    call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", date)
    call(capsys, fresh_app, "login", "--as", "sara.jahan@example.com")
    code, result = call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", date)
    assert code == 1
    assert "taken a moment ago" in jsonv.text(result["error"])
    assert result["next"] == f"{INVOCATION} state --date {date}"
    assert desk_states(capsys, fresh_app, date)["a1-d3"]["state"] == "taken"


@needs_chromium
def test_booking_a_second_desk_on_a_day_is_an_error(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "member")
    call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", date)
    code, result = call(capsys, fresh_app, "book", "desk", "a1-d4", "--date", date)
    assert code == 1
    assert "already have Hall, Desk 3" in jsonv.text(result["error"])
    assert desk_states(capsys, fresh_app, date)["a1-d4"]["state"] == "free"


@needs_chromium
def test_booking_on_a_friday_is_an_error(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    call(capsys, fresh_app, "login", "--as", "member")
    code, result = call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", next_friday())
    assert code == 1
    assert "isn't a Work Day" in jsonv.text(result["error"])


@needs_chromium
def test_booking_an_unknown_desk_names_the_command_that_lists_them(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    call(capsys, fresh_app, "login", "--as", "member")
    code, result = call(capsys, fresh_app, "book", "desk", "a9-d9", "--date", work_day_ahead())
    assert code == 1
    assert "a9-d9" in jsonv.text(result["error"])
    assert result["next"] == f"{INVOCATION} state"


@needs_chromium
def test_booking_before_signing_in_says_to_log_in(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    code, result = call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", work_day_ahead())
    assert code == 1
    assert result["next"] == SIGN_IN_NEXT


@needs_chromium
def test_a_dry_run_booking_says_what_would_happen_and_books_nothing(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "member")
    code, result = call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", date, "--dry-run")
    assert code == 0
    assert result["dry_run"] is True
    assert "a1-d3" in jsonv.text(result["summary"])
    assert desk_states(capsys, fresh_app, date)["a1-d3"]["state"] == "free"


@needs_chromium
def test_a_dry_run_booking_reports_a_refusal_like_a_real_one(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    call(capsys, fresh_app, "login", "--as", "member")
    code, result = call(
        capsys, fresh_app, "book", "desk", "a1-d3", "--date", next_friday(), "--dry-run"
    )
    assert code == 1
    assert "isn't a Work Day" in jsonv.text(result["error"])


def my_bookings(
    capsys: pytest.CaptureFixture[str], workspace: Workspace
) -> list[dict[str, jsonv.JSON]]:
    code, result = call(capsys, workspace, "goto", "my-bookings")
    assert code == 0
    return [jsonv.obj(entry) for entry in jsonv.arr(result["bookings"])]


def booking_id_of(capsys: pytest.CaptureFixture[str], workspace: Workspace, date: str) -> str:
    found = [entry for entry in my_bookings(capsys, workspace) if entry["date"] == date]
    assert len(found) == 1
    return str(found[0]["id"])


@needs_chromium
def test_my_bookings_lists_each_booking_with_its_id_and_status(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    call(capsys, fresh_app, "login", "--as", "member")
    assert my_bookings(capsys, fresh_app) == []
    date = work_day_ahead()
    call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", date)
    (entry,) = my_bookings(capsys, fresh_app)
    assert entry["date"] == date
    assert entry["where"] == "Hall, Desk 3"
    assert entry["status"] == "upcoming"
    assert entry["can_cancel"] is True
    assert str(entry["id"]).isdigit()


@needs_chromium
def test_cancelling_frees_the_desk_for_everyone_and_keeps_the_booking_in_history(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "rahim.khan@example.com")
    call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", date)
    booking_id = booking_id_of(capsys, fresh_app, date)
    code, result = call(capsys, fresh_app, "cancel", booking_id)
    assert code == 0
    assert result["booking"] == int(booking_id)
    assert "Cancelled" in jsonv.text(result["summary"])
    assert "Hall, Desk 3" in jsonv.text(result["summary"])
    assert desk_states(capsys, fresh_app, date)["a1-d3"]["state"] == "free"
    (entry,) = my_bookings(capsys, fresh_app)
    assert entry["status"] == "cancelled"
    assert entry["status_text"] == "Cancelled by you"
    assert entry["can_cancel"] is False
    call(capsys, fresh_app, "login", "--as", "sara.jahan@example.com")
    assert desk_states(capsys, fresh_app, date)["a1-d3"]["state"] == "free"


@needs_chromium
def test_cancelling_leaves_my_bookings_open_for_a_screenshot(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "member")
    call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", date)
    call(capsys, fresh_app, "cancel", booking_id_of(capsys, fresh_app, date))
    code, tree = call(capsys, fresh_app, "snapshot")
    assert code == 0
    assert "Cancelled by you" in jsonv.text(tree["snapshot"])


@needs_chromium
def test_cancelling_someone_elses_booking_is_an_error_that_says_what_to_do_next(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "rahim.khan@example.com")
    call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", date)
    booking_id = booking_id_of(capsys, fresh_app, date)
    call(capsys, fresh_app, "login", "--as", "sara.jahan@example.com")
    code, result = call(capsys, fresh_app, "cancel", booking_id)
    assert code == 1
    assert "belongs to someone else" in jsonv.text(result["error"])
    assert result["next"] == f"{INVOCATION} goto my-bookings"
    call(capsys, fresh_app, "login", "--as", "rahim.khan@example.com")
    assert desk_states(capsys, fresh_app, date)["a1-d3"]["state"] == "mine"


@needs_chromium
def test_cancelling_an_unknown_booking_names_the_command_that_lists_them(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    call(capsys, fresh_app, "login", "--as", "member")
    code, result = call(capsys, fresh_app, "cancel", "999")
    assert code == 1
    assert result["next"] == f"{INVOCATION} goto my-bookings"


@needs_chromium
def test_cancelling_twice_is_an_error(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "member")
    call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", date)
    booking_id = booking_id_of(capsys, fresh_app, date)
    call(capsys, fresh_app, "cancel", booking_id)
    code, result = call(capsys, fresh_app, "cancel", booking_id)
    assert code == 1
    assert "already cancelled" in jsonv.text(result["error"])


@needs_chromium
def test_cancelling_before_signing_in_says_to_log_in(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    code, result = call(capsys, fresh_app, "cancel", "1")
    assert code == 1
    assert result["next"] == SIGN_IN_NEXT


@needs_chromium
def test_a_dry_run_cancel_says_what_would_happen_and_cancels_nothing(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "member")
    call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", date)
    booking_id = booking_id_of(capsys, fresh_app, date)
    code, result = call(capsys, fresh_app, "cancel", booking_id, "--dry-run")
    assert code == 0
    assert result["dry_run"] is True
    assert booking_id in jsonv.text(result["summary"])
    assert "Hall, Desk 3" in jsonv.text(result["summary"])
    assert desk_states(capsys, fresh_app, date)["a1-d3"]["state"] == "mine"


@needs_chromium
def test_a_dry_run_cancel_reports_a_refusal_like_a_real_one(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    call(capsys, fresh_app, "login", "--as", "member")
    code, result = call(capsys, fresh_app, "cancel", "999", "--dry-run")
    assert code == 1
    assert result["next"] == f"{INVOCATION} goto my-bookings"


def book_room_at(
    capsys: pytest.CaptureFixture[str],
    workspace: Workspace,
    date: str,
    start: str,
    end: str,
    *extra: str,
    room: str = "mr1",
) -> tuple[int, Result]:
    return call(
        capsys,
        workspace,
        "book",
        "room",
        room,
        "--date",
        date,
        "--start",
        start,
        "--end",
        end,
        *extra,
    )


def room_slots(
    capsys: pytest.CaptureFixture[str], workspace: Workspace, date: str
) -> dict[str, jsonv.JSON]:
    room = desk_states(capsys, workspace, date)["mr1"]
    return {
        jsonv.text(jsonv.obj(slot)["start"]): jsonv.obj(slot)["state"]
        for slot in jsonv.arr(room["slots"])
    }


@needs_chromium
def test_booking_the_meeting_room_makes_it_mine_for_me_and_partly_booked_for_others(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "rahim.khan@example.com")
    code, booked = book_room_at(capsys, fresh_app, date, "10:00", "11:30")
    assert code == 0
    assert booked["ok"] is True
    assert f"/meeting-rooms?date={date}" in jsonv.text(booked["url"])
    assert "Meeting Room" in jsonv.text(booked["summary"])
    assert f"10:00{EN_DASH}11:30" in jsonv.text(booked["summary"])
    assert desk_states(capsys, fresh_app, date)["mr1"]["state"] == "mine"
    mine = room_slots(capsys, fresh_app, date)
    assert [mine[start] for start in ("09:30", "10:00", "10:30", "11:00", "11:30")] == [
        "free",
        "mine",
        "mine",
        "mine",
        "free",
    ]
    call(capsys, fresh_app, "login", "--as", "sara.jahan@example.com")
    room = desk_states(capsys, fresh_app, date)["mr1"]
    assert room["state"] == "partly_booked"
    slot = jsonv.obj(jsonv.arr(room["slots"])[2])
    assert slot["state"] == "taken"
    assert slot["owner"] == {"initials": "RA", "name": "rahim.khan"}


@needs_chromium
def test_booking_the_meeting_room_leaves_the_timeline_open_for_a_screenshot(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    call(capsys, fresh_app, "login", "--as", "member")
    book_room_at(capsys, fresh_app, work_day_ahead(), "10:00", "11:00")
    code, shot = call(capsys, fresh_app, "screenshot", "room.png", "--viewport", "phone")
    assert code == 0
    assert Path(jsonv.text(shot["path"])).is_file()
    code, tree = call(capsys, fresh_app, "snapshot")
    assert code == 0
    assert "Meeting Room, capacity 8, mine" in jsonv.text(tree["snapshot"])


@needs_chromium
@pytest.mark.parametrize(
    ("start", "end", "message"),
    [
        ("10:00", "12:30", "at most 2 hours"),
        ("10:15", "11:00", "half hour"),
        ("11:00", "10:30", "end after the start"),
    ],
)
def test_a_refused_room_booking_is_an_error_that_says_what_to_do_next(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace, start: str, end: str, message: str
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "member")
    code, result = book_room_at(capsys, fresh_app, date, start, end)
    assert code == 1
    assert message in jsonv.text(result["error"])
    assert result["next"] == f"{INVOCATION} state --date {date}"
    assert desk_states(capsys, fresh_app, date)["mr1"]["state"] == "free"


@needs_chromium
def test_overlapping_another_members_room_booking_is_an_error(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "rahim.khan@example.com")
    book_room_at(capsys, fresh_app, date, "10:00", "11:00")
    call(capsys, fresh_app, "login", "--as", "sara.jahan@example.com")
    code, result = book_room_at(capsys, fresh_app, date, "10:30", "11:30")
    assert code == 1
    assert "already held" in jsonv.text(result["error"])
    code, back_to_back = book_room_at(capsys, fresh_app, date, "11:00", "12:00")
    assert code == 0
    assert back_to_back["ok"] is True


@needs_chromium
def test_a_room_booking_on_a_friday_is_an_error(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    call(capsys, fresh_app, "login", "--as", "member")
    code, result = book_room_at(capsys, fresh_app, next_friday(), "10:00", "11:00")
    assert code == 1
    assert "isn't a Work Day" in jsonv.text(result["error"])


@needs_chromium
def test_booking_an_unknown_room_names_the_command_that_lists_them(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    call(capsys, fresh_app, "login", "--as", "member")
    code, result = book_room_at(capsys, fresh_app, work_day_ahead(), "10:00", "11:00", room="mr9")
    assert code == 1
    assert "mr9" in jsonv.text(result["error"])
    assert result["next"] == f"{INVOCATION} state"


@needs_chromium
def test_a_dry_run_room_booking_says_what_would_happen_and_books_nothing(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "member")
    code, result = book_room_at(capsys, fresh_app, date, "10:00", "11:00", "--dry-run")
    assert code == 0
    assert result["dry_run"] is True
    assert "mr1" in jsonv.text(result["summary"])
    assert desk_states(capsys, fresh_app, date)["mr1"]["state"] == "free"


@needs_chromium
def test_a_dry_run_room_booking_reports_a_refusal_like_a_real_one(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    call(capsys, fresh_app, "login", "--as", "member")
    code, result = book_room_at(capsys, fresh_app, work_day_ahead(), "10:00", "13:00", "--dry-run")
    assert code == 1
    assert "at most 2 hours" in jsonv.text(result["error"])


@needs_chromium
def test_a_room_booking_shows_in_my_bookings_and_can_be_cancelled(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "member")
    book_room_at(capsys, fresh_app, date, "10:00", "11:30")
    (entry,) = my_bookings(capsys, fresh_app)
    assert entry["where"] == "Meeting Room"
    assert jsonv.text(entry["when"]).endswith(f"10:00{EN_DASH}11:30")
    assert entry["can_cancel"] is True
    code, cancelled = call(capsys, fresh_app, "cancel", str(entry["id"]))
    assert code == 0
    assert cancelled["status"] == "Cancelled by you"
    assert desk_states(capsys, fresh_app, date)["mr1"]["state"] == "free"


def test_a_room_booking_without_times_says_how_to_give_them(
    idle: Workspace, capsys: pytest.CaptureFixture[str]
) -> None:
    code, result = call(capsys, idle, "book", "room", "mr1", "--date", "2026-12-01")
    assert code == 1
    assert "--start" in jsonv.text(result["error"])
    assert "--end" in jsonv.text(result["error"])
    assert jsonv.text(result["next"]).startswith(f"{INVOCATION} book room mr1 --date 2026-12-01")


def test_times_only_apply_to_rooms(idle: Workspace, capsys: pytest.CaptureFixture[str]) -> None:
    code, result = call(
        capsys, idle, "book", "desk", "a1-d3", "--date", "2026-12-01", "--start", "10:00"
    )
    assert code == 1
    assert "rooms" in jsonv.text(result["error"])
    assert jsonv.text(result["next"]).startswith(INVOCATION)


def test_a_time_that_is_not_hh_mm_is_refused_with_an_example(
    idle: Workspace, capsys: pytest.CaptureFixture[str]
) -> None:
    code, result = book_room_at(capsys, idle, "2026-12-01", "ten", "11:00")
    assert code == 1
    assert "HH:MM" in jsonv.text(result["error"])


def admin_holds(
    capsys: pytest.CaptureFixture[str], workspace: Workspace, date: str
) -> list[dict[str, jsonv.JSON]]:
    code, result = call(capsys, workspace, "goto", "admin", "--date", date)
    assert code == 0
    return [jsonv.obj(entry) for entry in jsonv.arr(result["holds"])]


@needs_chromium
def test_goto_admin_lists_who_holds_what_for_the_date(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "rahim.khan@example.com")
    call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", date)
    call(capsys, fresh_app, "login", "--as", "admin")
    (hold,) = admin_holds(capsys, fresh_app, date)
    assert hold["space"] == "a1-d3"
    assert hold["owner"] == "rahim.khan"
    assert hold["times"] == "all day"
    assert hold["can_cancel"] is True


@needs_chromium
def test_an_admin_cancels_a_members_booking_and_the_owner_sees_cancelled_by_admin(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "rahim.khan@example.com")
    call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", date)
    booking_id = booking_id_of(capsys, fresh_app, date)
    call(capsys, fresh_app, "login", "--as", "admin")
    code, result = call(capsys, fresh_app, "cancel", booking_id)
    assert code == 0
    assert result["status"] == "Cancelled by admin"
    assert admin_holds(capsys, fresh_app, date) == []
    assert desk_states(capsys, fresh_app, date)["a1-d3"]["state"] == "free"
    call(capsys, fresh_app, "login", "--as", "rahim.khan@example.com")
    (entry,) = my_bookings(capsys, fresh_app)
    assert entry["status_text"] == "Cancelled by admin"


def admin_blocks(
    capsys: pytest.CaptureFixture[str], workspace: Workspace, date: str
) -> list[dict[str, jsonv.JSON]]:
    code, result = call(capsys, workspace, "goto", "admin", "--date", date)
    assert code == 0
    return [jsonv.obj(entry) for entry in jsonv.arr(result["blocks"])]


@needs_chromium
def test_an_admin_blocks_a_desk_and_the_member_booking_it_covered_is_cancelled(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "rahim.khan@example.com")
    call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", date)
    call(capsys, fresh_app, "login", "--as", "admin")
    code, result = call(capsys, fresh_app, "block", "desk", "a1-d3", "--from", date, "--to", date)
    assert code == 0
    assert result["ok"] is True
    assert len(jsonv.arr(result["cancelled"])) == 1
    assert "Hall, Desk 3" in jsonv.text(result["summary"])
    assert desk_states(capsys, fresh_app, date)["a1-d3"]["state"] == "blocked"
    (listed,) = admin_blocks(capsys, fresh_app, date)
    assert listed["id"] == result["block"]
    assert listed["scope"] == "a1-d3"
    call(capsys, fresh_app, "login", "--as", "rahim.khan@example.com")
    (entry,) = my_bookings(capsys, fresh_app)
    assert entry["status_text"] == "Cancelled by admin"
    code, refused = call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", date)
    assert code == 1
    assert "blocked" in jsonv.text(refused["error"])
    assert refused["next"] == f"{INVOCATION} state --date {date}"


@needs_chromium
def test_a_dry_run_block_returns_the_preview_and_blocks_nothing(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "rahim.khan@example.com")
    call(capsys, fresh_app, "book", "desk", "a1-d3", "--date", date)
    call(capsys, fresh_app, "login", "--as", "admin")
    code, result = call(
        capsys, fresh_app, "block", "office", "--from", date, "--to", date, "--dry-run"
    )
    assert code == 0
    assert result["dry_run"] is True
    (cancelled,) = jsonv.arr(result["cancels"])
    assert "rahim.khan" in jsonv.text(cancelled)
    assert "Hall, Desk 3" in jsonv.text(cancelled)
    assert admin_blocks(capsys, fresh_app, date) == []
    assert desk_states(capsys, fresh_app, date)["a1-d3"]["state"] == "taken"


@needs_chromium
def test_an_office_block_blocks_every_space_and_lifting_frees_them(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "admin")
    code, result = call(capsys, fresh_app, "block", "office", "--from", date, "--to", date)
    assert code == 0
    states = desk_states(capsys, fresh_app, date)
    assert {jsonv.text(space["state"]) for space in states.values()} == {"blocked"}
    code, lifted = call(capsys, fresh_app, "lift", str(result["block"]))
    assert code == 0
    assert "stay cancelled" in jsonv.text(lifted["summary"])
    freed = desk_states(capsys, fresh_app, date)
    assert {jsonv.text(space["state"]) for space in freed.values()} == {"free"}
    assert admin_blocks(capsys, fresh_app, date) == []


@needs_chromium
def test_blocking_the_meeting_room_blocks_its_slots(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "admin")
    code, _ = call(capsys, fresh_app, "block", "room", "mr1", "--from", date, "--to", date)
    assert code == 0
    assert desk_states(capsys, fresh_app, date)["mr1"]["state"] == "blocked"
    assert set(room_slots(capsys, fresh_app, date).values()) == {"blocked"}


BAD_BLOCKS = [
    pytest.param(["desk", "a1-d3", "--from", "LATER", "--to", "DATE"], "before", "block desk"),
    pytest.param(["desk", "a1-d3", "--from", "2020-01-05", "--to", "DATE"], "past", "block desk"),
    pytest.param(["desk", "smoke-d1", "--from", "DATE", "--to", "DATE"], "no such", "state"),
    pytest.param(["room", "a1-d3", "--from", "DATE", "--to", "DATE"], "a desk", "block desk"),
    pytest.param(["desk", "--from", "DATE", "--to", "DATE"], "say which desk", "block desk"),
    pytest.param(["office", "a1-d3", "--from", "DATE", "--to", "DATE"], "no id", "block office"),
]


@needs_chromium
@pytest.mark.parametrize(("argv", "message", "next_start"), BAD_BLOCKS)
def test_a_bad_block_is_an_error_that_says_what_to_do_next(
    capsys: pytest.CaptureFixture[str],
    fresh_app: Workspace,
    argv: list[str],
    message: str,
    next_start: str,
) -> None:
    date = work_day_ahead()
    later = work_day_ahead(3)
    call(capsys, fresh_app, "login", "--as", "admin")
    real = [part.replace("DATE", date).replace("LATER", later) for part in argv]
    code, result = call(capsys, fresh_app, "block", *real)
    assert code == 1
    assert message in jsonv.text(result["error"]).lower()
    assert jsonv.text(result["next"]).startswith(f"{INVOCATION} {next_start}")
    assert admin_blocks(capsys, fresh_app, date) == []


@needs_chromium
def test_a_member_cannot_block_and_is_told_to_sign_in_as_an_admin(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "member")
    for extra in ([], ["--dry-run"]):
        code, result = call(
            capsys, fresh_app, "block", "office", "--from", date, "--to", date, *extra
        )
        assert code == 1
        assert result["next"] == f"{INVOCATION} login --as admin"


@needs_chromium
def test_blocking_before_signing_in_says_to_log_in(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    code, result = call(capsys, fresh_app, "block", "office", "--from", date, "--to", date)
    assert code == 1
    assert result["next"] == SIGN_IN_NEXT


@needs_chromium
def test_lifting_an_unknown_block_names_the_command_that_lists_them(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    call(capsys, fresh_app, "login", "--as", "admin")
    for extra in ([], ["--dry-run"]):
        code, result = call(capsys, fresh_app, "lift", "99", *extra)
        assert code == 1
        assert result["next"] == f"{INVOCATION} goto admin"


@needs_chromium
def test_a_dry_run_lift_lifts_nothing(
    capsys: pytest.CaptureFixture[str], fresh_app: Workspace
) -> None:
    date = work_day_ahead()
    call(capsys, fresh_app, "login", "--as", "admin")
    _, made = call(capsys, fresh_app, "block", "desk", "a1-d3", "--from", date, "--to", date)
    code, result = call(capsys, fresh_app, "lift", str(made["block"]), "--dry-run")
    assert code == 0
    assert result["dry_run"] is True
    assert len(admin_blocks(capsys, fresh_app, date)) == 1
