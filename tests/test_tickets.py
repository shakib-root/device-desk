from devdriver import tickets


def ticket(
    number: int, body: str = "", state: str = "OPEN", labels: tuple[str, ...] = ("agent-ready",)
) -> tickets.Ticket:
    return tickets.Ticket(number, f"T{number}", body, state, frozenset(labels))


def test_blockers_reads_only_the_blocked_by_section() -> None:
    body = "## Parent\n\n#1\n\n## Blocked by\n\n- #3\n- #17\n\n## Notes\n\nSee #99"
    assert tickets.blockers(body) == [3, 17]


def test_no_blocked_by_section_means_no_blockers() -> None:
    assert tickets.blockers("## Blocked by\n\nNone (can start immediately)") == []
    assert tickets.blockers("no headings at all, mentions #4") == []


def test_next_ticket_is_lowest_unblocked_ready_ticket() -> None:
    all_tickets = [
        ticket(1, labels=("spec",)),
        ticket(2, state="CLOSED"),
        ticket(3, "## Blocked by\n\n- #2\n- #17"),
        ticket(4, "## Blocked by\n\n- #2"),
        ticket(17, "## Blocked by\n\n- #2"),
    ]
    chosen = tickets.next_ticket(all_tickets)
    assert chosen is not None
    assert chosen.number == 4


def test_held_tickets_are_skipped() -> None:
    all_tickets = [
        ticket(2, labels=("agent-ready", "needs-human")),
        ticket(3, labels=("agent-ready", "agent-failed")),
        ticket(5),
    ]
    chosen = tickets.next_ticket(all_tickets)
    assert chosen is not None
    assert chosen.number == 5


def test_unknown_blocker_counts_as_open() -> None:
    assert tickets.next_ticket([ticket(3, "## Blocked by\n\n- #404")]) is None


def test_stalled_lists_open_blockers() -> None:
    all_tickets = [ticket(2, labels=("needs-human",)), ticket(3, "## Blocked by\n\n- #2")]
    assert tickets.stalled(all_tickets) == {3: [2]}
