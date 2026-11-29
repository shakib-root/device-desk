import datetime as dt
from dataclasses import asdict, dataclass, field
from pathlib import Path

from devdriver import clock, jsonv
from devdriver.sessions import Session

STATUS_HEADER = """# Run status

Updated by `scripts/drive.py` after every step. Times are Asia/Dhaka.

## Human minutes at gates

Add a row each time you act at a gate.

| Date | Gate | Minutes |
|---|---|---|

## Steps

| Time | Ticket | Attempt | Step | Result | Model | Tokens | Cost (USD) | Minutes |
|---|---|---|---|---|---|---|---|---|
"""

CORRECTIONS_HEADER = """# Corrections

Each entry: date, ticket, correction, and the layer the fix went into
(lint rule, type, test, API change, skill, prompt, or none yet).
The second time the same correction appears, encode it as a check.

| Date | Ticket | Correction | Layer |
|---|---|---|---|
"""


@dataclass
class State:
    last_wrapped: str = ""
    failures: dict[str, int] = field(default_factory=dict[str, int])
    persona_round: str = ""
    real_feedback_hash: str = ""
    retro_done: bool = False
    stall_reported: str = ""
    phase_issue: str = ""

    def failures_for(self, ticket: int) -> int:
        return self.failures.get(str(ticket), 0)

    def set_failures(self, ticket: int, count: int) -> None:
        self.failures[str(ticket)] = count


def load_state(path: Path) -> State:
    if not path.exists():
        yesterday = clock.now().date() - dt.timedelta(days=1)
        return State(last_wrapped=yesterday.isoformat())
    data = jsonv.obj(jsonv.parse(path.read_text()))
    failures = {key: jsonv.integer(value) for key, value in jsonv.obj(data["failures"]).items()}
    return State(
        last_wrapped=jsonv.text(data.get("last_wrapped")),
        failures=failures,
        persona_round=jsonv.text(data.get("persona_round")),
        real_feedback_hash=jsonv.text(data.get("real_feedback_hash")),
        retro_done=data.get("retro_done") is True,
        stall_reported=jsonv.text(data.get("stall_reported")),
        phase_issue=jsonv.text(data.get("phase_issue")),
    )


def save_state(path: Path, state: State) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(jsonv.dump(asdict(state)))


def status_row(
    path: Path,
    ticket: str,
    attempt: str,
    step: str,
    result: str,
    session: Session | None = None,
) -> None:
    if not path.exists():
        path.write_text(STATUS_HEADER)
    model = session.role.model if session else "script"
    tokens = f"{session.tokens:,}" if session else ""
    cost = f"{session.cost_usd:.2f}" if session else ""
    minutes = f"{session.duration_s / 60:.1f}" if session else ""
    cells = [clock.stamp(clock.now()), ticket, attempt, step, result, model, tokens, cost, minutes]
    clean = [cell.replace("|", "/").replace("\n", " ") for cell in cells]
    with path.open("a") as handle:
        handle.write("| " + " | ".join(clean) + " |\n")


def correction(path: Path, ticket: str, text: str, layer: str) -> None:
    if not path.exists():
        path.write_text(CORRECTIONS_HEADER)
    today = clock.now().date().isoformat()
    cells = [today, ticket, text, layer]
    clean = [cell.replace("|", "/").replace("\n", " ") for cell in cells]
    with path.open("a") as handle:
        handle.write("| " + " | ".join(clean) + " |\n")
