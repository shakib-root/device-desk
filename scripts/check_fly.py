import re
import sys
import tomllib
from pathlib import Path
from typing import Any, cast

APP = "nc-devicedesk"
REGION = "sin"
VM_SIZE = "shared-cpu-1x"
VM_MEMORY = "256mb"
VOLUME_SIZE = "1gb"
AUTO_STOP = "suspend"
ONE_MACHINE_STRATEGIES = frozenset({"immediate", "rolling"})
GUIDANCE = (
    "ADR 0003 pins DeviceDesk to one auto-suspending 256 MB machine in Singapore. "
    "Change the ADR first if the limit really has to move."
)
DEPLOY_COMMAND = re.compile(r"\b(?:flyctl|fly)\s+deploy\b")
SCALE_COMMAND = re.compile(r"\b(?:flyctl|fly)\s+(?:scale|machine\s+clone|machines\s+clone)\b")


def _tables(config: dict[str, Any], key: str) -> list[dict[str, Any]]:
    value = config.get(key)
    if isinstance(value, dict):
        return [cast(dict[str, Any], value)]
    if isinstance(value, list):
        items = cast(list[object], value)
        return [item for item in items if isinstance(item, dict)]
    return []


def _normal(value: object) -> str:
    return str(value).strip().lower().replace(" ", "")


def check_fly_config(config: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    if config.get("app") != APP:
        problems.append(f"app is {config.get('app')!r}, but it must be {APP!r}.")
    if config.get("primary_region") != REGION:
        problems.append(
            f"primary_region is {config.get('primary_region')!r}, but region must be {REGION!r}."
        )

    vms = _tables(config, "vm")
    if len(vms) != 1:
        problems.append(f"There are {len(vms)} [[vm]] tables, but it must be exactly one machine.")
    for vm in vms:
        if _normal(vm.get("size")) != VM_SIZE:
            problems.append(f"vm size is {vm.get('size')!r}, but it must be {VM_SIZE!r}.")
        if _normal(vm.get("memory")) != VM_MEMORY:
            problems.append(f"vm memory is {vm.get('memory')!r}, but it must be 256 MB ('256mb').")

    processes = config.get("processes")
    if isinstance(processes, dict) and len(cast(dict[str, Any], processes)) > 1:
        problems.append("There is more than one process group, which means more than one machine.")

    strategy = _tables(config, "deploy")
    for deploy in strategy:
        chosen = deploy.get("strategy", "rolling")
        if chosen not in ONE_MACHINE_STRATEGIES:
            problems.append(
                f"deploy strategy is {chosen!r}, which runs a second machine. "
                "Keep it to one machine: use 'immediate' or 'rolling'."
            )

    services = [*_tables(config, "http_service"), *_tables(config, "services")]
    if not services:
        problems.append("There is no [http_service], so auto_stop_machines can't be 'suspend'.")
    for service in services:
        if service.get("auto_stop_machines") != AUTO_STOP:
            problems.append(
                f"auto_stop_machines is {service.get('auto_stop_machines')!r}, "
                f"but it must be {AUTO_STOP!r}."
            )
        minimum = service.get("min_machines_running", 0)
        if not isinstance(minimum, int) or isinstance(minimum, bool) or minimum > 1:
            problems.append(
                f"min_machines_running is {minimum!r}, but it must allow only one machine."
            )

    mounts = _tables(config, "mounts")
    if len(mounts) != 1:
        problems.append(f"There are {len(mounts)} [mounts], but there must be one volume.")
    for mount in mounts:
        size = mount.get("initial_size")
        if size is not None and _normal(size) != VOLUME_SIZE:
            problems.append(f"volume initial_size is {size!r}, but it must be 1 GB ('1gb').")
    return problems


def _logical_lines(text: str) -> list[str]:
    return re.sub(r"\\\r?\n", " ", text).splitlines()


def check_deploy_commands(workflows: Path) -> list[str]:
    problems: list[str] = []
    for path in sorted([*workflows.glob("*.yml"), *workflows.glob("*.yaml")]):
        for number, line in enumerate(_logical_lines(path.read_text()), start=1):
            if SCALE_COMMAND.search(line):
                problems.append(
                    f"{path.name}: line {number} scales or clones machines. "
                    "Remove it: there is only ever one machine."
                )
            if DEPLOY_COMMAND.search(line) and "--ha=false" not in line:
                problems.append(
                    f"{path.name}: line {number} runs flyctl deploy without --ha=false, "
                    "which lets Fly create a second machine."
                )
    return problems


def main() -> int:
    repo = Path(__file__).resolve().parent.parent
    config_path = repo / "fly.toml"
    if not config_path.is_file():
        print("fly.toml is missing. Add it at the repo root.")
        return 1
    problems = check_fly_config(tomllib.loads(config_path.read_text()))
    problems.extend(check_deploy_commands(repo / ".github" / "workflows"))
    if problems:
        for problem in problems:
            print(f"- {problem}")
        print(GUIDANCE)
        return 1
    print("fly.toml and the deploy workflows stay within ADR 0003.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
