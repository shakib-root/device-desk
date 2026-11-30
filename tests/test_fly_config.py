import tomllib
from pathlib import Path

import pytest

from check_fly import check_deploy_commands, check_fly_config

REPO = Path(__file__).parent.parent

GOOD = """
app = "nc-devicedesk"
primary_region = "sin"

[env]
DEVICEDESK_DATABASE = "/data/devicedesk.sqlite3"

[mounts]
source = "devicedesk_data"
destination = "/data"
initial_size = "1gb"

[http_service]
internal_port = 8080
auto_stop_machines = "suspend"
auto_start_machines = true
min_machines_running = 0

[[vm]]
size = "shared-cpu-1x"
memory = "256mb"
"""


def problems_in(text: str) -> list[str]:
    return check_fly_config(tomllib.loads(text))


def test_the_committed_fly_config_passes() -> None:
    assert check_fly_config(tomllib.loads((REPO / "fly.toml").read_text())) == []


def test_the_committed_workflows_pass() -> None:
    assert check_deploy_commands(REPO / ".github" / "workflows") == []


def test_a_good_config_has_no_problems() -> None:
    assert problems_in(GOOD) == []


@pytest.mark.parametrize(
    ("before", "after", "mentions"),
    [
        ('primary_region = "sin"', 'primary_region = "iad"', "region"),
        ('app = "nc-devicedesk"', 'app = "other"', "app"),
        ('memory = "256mb"', 'memory = "512mb"', "256"),
        ('size = "shared-cpu-1x"', 'size = "performance-2x"', "shared-cpu-1x"),
        ('auto_stop_machines = "suspend"', 'auto_stop_machines = "stop"', "suspend"),
        ('auto_stop_machines = "suspend"', "auto_stop_machines = false", "suspend"),
        ('auto_stop_machines = "suspend"', "auto_stop_machines = true", "suspend"),
        ("min_machines_running = 0", "min_machines_running = 2", "one machine"),
        ('initial_size = "1gb"', 'initial_size = "10gb"', "1 GB"),
    ],
)
def test_a_limit_being_exceeded_is_named(before: str, after: str, mentions: str) -> None:
    problems = problems_in(GOOD.replace(before, after))
    assert problems
    assert any(mentions in problem for problem in problems)


def test_a_missing_auto_stop_is_refused() -> None:
    assert problems_in(GOOD.replace('auto_stop_machines = "suspend"\n', ""))


def test_a_second_vm_is_refused() -> None:
    doubled = GOOD + '\n[[vm]]\nsize = "shared-cpu-1x"\nmemory = "256mb"\n'
    assert any("one machine" in problem for problem in problems_in(doubled))


def test_a_second_process_group_is_refused() -> None:
    grouped = GOOD + '\n[processes]\napp = "devicedesk"\nworker = "devicedesk-worker"\n'
    assert any("one machine" in problem for problem in problems_in(grouped))


def test_a_second_http_service_with_another_auto_stop_is_refused() -> None:
    extra = GOOD + '\n[[services]]\ninternal_port = 9000\nauto_stop_machines = "stop"\n'
    assert any("suspend" in problem for problem in problems_in(extra))


def test_a_deploy_strategy_that_runs_two_machines_is_refused() -> None:
    bluegreen = GOOD + '\n[deploy]\nstrategy = "bluegreen"\n'
    assert any("one machine" in problem for problem in problems_in(bluegreen))


def write_workflow(folder: Path, body: str) -> None:
    (folder / "deploy.yml").write_text(body)


def test_a_deploy_without_ha_false_is_refused(tmp_path: Path) -> None:
    write_workflow(tmp_path, "run: flyctl deploy --remote-only --app nc-devicedesk\n")
    assert any("--ha=false" in problem for problem in check_deploy_commands(tmp_path))


def test_scaling_in_a_workflow_is_refused(tmp_path: Path) -> None:
    write_workflow(tmp_path, "run: flyctl scale count 2 --app nc-devicedesk\n")
    assert any("scale" in problem for problem in check_deploy_commands(tmp_path))


def test_a_deploy_with_ha_false_on_a_continued_line_passes(tmp_path: Path) -> None:
    write_workflow(
        tmp_path,
        "run: |\n  flyctl deploy --remote-only \\\n    --ha=false --app nc-devicedesk\n",
    )
    assert check_deploy_commands(tmp_path) == []
