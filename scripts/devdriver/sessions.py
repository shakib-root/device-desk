import datetime as dt
import os
import re
import signal
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from devdriver import clock, jsonv

LIMIT_PATTERN = re.compile(
    r"usage limit|rate limit|limit reached|out of (extra )?usage"
    r"|hit your [\w -]*limit|\d+-hour limit|weekly limit",
    re.I,
)
RESET_EPOCH = re.compile(r"\|(\d{10})\b")
RESET_CLOCK = re.compile(r"resets\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b(?:\s*\(([\w/+-]+)\))?", re.I)
DEFAULT_LIMIT_WAIT = dt.timedelta(minutes=30)


@dataclass(frozen=True)
class Role:
    name: str
    model: str
    effort: str | None
    timeout_minutes: int
    max_turns: int | None


@dataclass(frozen=True)
class Session:
    role: Role
    ok: bool
    text: str
    structured: jsonv.JSON
    subtype: str
    timed_out: bool
    limited_until: dt.datetime | None
    input_tokens: int
    output_tokens: int
    cost_usd: float
    duration_s: float
    log: Path
    session_id: str
    denials: list[str]

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens


def load_roles(path: Path) -> dict[str, Role]:
    raw = cast("dict[str, object]", tomllib.loads(path.read_text()))
    roles: dict[str, Role] = {}
    for name, value in raw.items():
        table = cast("dict[str, object]", value)
        effort = table.get("effort")
        max_turns = table.get("max_turns")
        roles[name] = Role(
            name=name,
            model=str(table["model"]),
            effort=str(effort) if effort is not None else None,
            timeout_minutes=int(cast("int", table["timeout_minutes"])),
            max_turns=int(cast("int", max_turns)) if max_turns is not None else None,
        )
    return roles


def limit_reset(message: str, moment: dt.datetime) -> dt.datetime | None:
    if not LIMIT_PATTERN.search(message):
        return None
    found = RESET_EPOCH.search(message)
    if found is not None:
        return dt.datetime.fromtimestamp(int(found.group(1)), tz=clock.DHAKA)
    stated = RESET_CLOCK.search(message)
    if stated is not None:
        return next_clock_time(stated, moment)
    return moment + DEFAULT_LIMIT_WAIT


def next_clock_time(stated: re.Match[str], moment: dt.datetime) -> dt.datetime:
    hour = int(stated.group(1)) % 12 + (12 if stated.group(3).lower() == "pm" else 0)
    minute = int(stated.group(2) or 0)
    zone = reset_zone(stated.group(4))
    local = moment.astimezone(zone)
    reset = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if reset <= local:
        reset += dt.timedelta(days=1)
    return reset.astimezone(clock.DHAKA)


def reset_zone(name: str | None) -> dt.tzinfo:
    if name is None:
        return clock.DHAKA
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError, ValueError:
        return clock.DHAKA


def command(
    role: Role, prompt: str, schema: jsonv.JSON | None, extra_dirs: tuple[Path, ...] = ()
) -> list[str]:
    args = [
        "claude",
        "-p",
        prompt,
        "--model",
        role.model,
        "--output-format",
        "json",
        "--permission-mode",
        "acceptEdits",
    ]
    if role.effort:
        args += ["--effort", role.effort]
    if role.max_turns:
        args += ["--max-turns", str(role.max_turns)]
    if schema is not None:
        args += ["--json-schema", jsonv.dump(schema)]
    for directory in extra_dirs:
        args += ["--add-dir", str(directory)]
    return args


def run(
    role: Role,
    prompt: str,
    cwd: Path,
    log_dir: Path,
    name: str,
    schema: jsonv.JSON | None = None,
    extra_dirs: tuple[Path, ...] = (),
) -> Session:
    log_dir.mkdir(parents=True, exist_ok=True)
    out_path = log_dir / f"{name}.json"
    err_path = log_dir / f"{name}.stderr"
    (log_dir / f"{name}.prompt.md").write_text(prompt)
    started = clock.now()
    timed_out = False
    with out_path.open("w") as out, err_path.open("w") as err:
        process = subprocess.Popen(
            command(role, prompt, schema, extra_dirs),
            cwd=cwd,
            stdout=out,
            stderr=err,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
        try:
            process.wait(timeout=role.timeout_minutes * 60)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
    duration = (clock.now() - started).total_seconds()
    return parse(role, out_path, err_path, timed_out, duration)


def parse(role: Role, out_path: Path, err_path: Path, timed_out: bool, duration: float) -> Session:
    raw = out_path.read_text().strip()
    stderr = err_path.read_text() if err_path.exists() else ""
    data: dict[str, jsonv.JSON] = {}
    if raw:
        try:
            data = jsonv.obj(jsonv.parse(raw))
        except ValueError, TypeError:
            data = {}
    usage = data.get("usage")
    usage_obj = jsonv.obj(usage) if isinstance(usage, dict) else {}
    input_tokens = sum(
        jsonv.integer(usage_obj.get(key))
        for key in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    )
    text = jsonv.text(data.get("result")) if isinstance(data.get("result"), str) else ""
    subtype = jsonv.text(data.get("subtype"), "no-output")
    is_error = data.get("is_error") is True or subtype != "success"
    limited = limit_reset(f"{text}\n{stderr}", clock.now()) if is_error else None
    if timed_out:
        subtype = "timeout"
    return Session(
        role=role,
        ok=not is_error and not timed_out,
        text=text or stderr.strip()[-4000:],
        structured=data.get("structured_output"),
        subtype=subtype,
        timed_out=timed_out,
        limited_until=limited,
        input_tokens=input_tokens,
        output_tokens=jsonv.integer(usage_obj.get("output_tokens")),
        cost_usd=jsonv.number(data.get("total_cost_usd")),
        duration_s=duration,
        log=out_path,
        session_id=jsonv.text(data.get("session_id"))
        if isinstance(data.get("session_id"), str)
        else "",
        denials=denials(data.get("permission_denials")),
    )


def denials(value: jsonv.JSON) -> list[str]:
    if not isinstance(value, list):
        return []
    found: list[str] = []
    for item in value:
        if isinstance(item, dict):
            tool = item.get("tool_name")
            tool_input = item.get("tool_input")
            detail = jsonv.dump(tool_input) if tool_input is not None else ""
            found.append(f"{tool if isinstance(tool, str) else '?'} {detail}".strip()[:300])
        else:
            found.append(jsonv.dump(item)[:300])
    return found
