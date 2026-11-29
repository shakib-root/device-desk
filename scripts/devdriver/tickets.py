import re
from dataclasses import dataclass

from devdriver import jsonv

BLOCKED_BY = re.compile(r"^##\s+Blocked by\s*$", re.MULTILINE | re.IGNORECASE)
NEXT_HEADING = re.compile(r"^##\s", re.MULTILINE)
ISSUE_REF = re.compile(r"#(\d+)")

READY = "agent-ready"
HELD = frozenset({"needs-human", "agent-failed"})


@dataclass(frozen=True)
class Ticket:
    number: int
    title: str
    body: str
    state: str
    labels: frozenset[str]

    @property
    def is_open(self) -> bool:
        return self.state.upper() == "OPEN"

    @property
    def blockers(self) -> list[int]:
        return blockers(self.body)


def blockers(body: str) -> list[int]:
    heading = BLOCKED_BY.search(body)
    if heading is None:
        return []
    rest = body[heading.end() :]
    following = NEXT_HEADING.search(rest)
    section = rest if following is None else rest[: following.start()]
    return sorted({int(found) for found in ISSUE_REF.findall(section)})


def from_gh(value: jsonv.JSON) -> Ticket:
    item = jsonv.obj(value)
    labels = frozenset(
        jsonv.text(jsonv.obj(label).get("name")) for label in jsonv.arr(item.get("labels"))
    )
    return Ticket(
        number=jsonv.integer(item.get("number")),
        title=jsonv.text(item.get("title")),
        body=jsonv.text(item.get("body")),
        state=jsonv.text(item.get("state")),
        labels=labels,
    )


def ready(tickets: list[Ticket]) -> list[Ticket]:
    return [t for t in tickets if t.is_open and READY in t.labels and not (t.labels & HELD)]


def open_blockers(ticket: Ticket, by_number: dict[int, Ticket]) -> list[int]:
    return [n for n in ticket.blockers if n not in by_number or by_number[n].is_open]


def next_ticket(tickets: list[Ticket]) -> Ticket | None:
    by_number = {t.number: t for t in tickets}
    for ticket in sorted(ready(tickets), key=lambda t: t.number):
        if not open_blockers(ticket, by_number):
            return ticket
    return None


def stalled(tickets: list[Ticket]) -> dict[int, list[int]]:
    by_number = {t.number: t for t in tickets}
    return {t.number: open_blockers(t, by_number) for t in ready(tickets)}
