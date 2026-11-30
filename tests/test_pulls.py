from devdriver import jsonv, pulls


def pull(
    branch: str = "settings/read-tools",
    draft: bool = False,
    from_fork: bool = False,
    labels: tuple[str, ...] = (),
) -> pulls.OpenPull:
    return pulls.OpenPull(7, "Title", branch, "abc123", draft, from_fork, frozenset(labels))


def test_a_pull_from_any_session_waits_for_review_until_the_status_settles() -> None:
    assert pulls.awaits_review(pull(), "")
    assert pulls.awaits_review(pull(), "pending")
    assert pulls.awaits_review(pull("agent/eod-2026-11-30-corrections"), "")
    for settled in ("success", "failure", "error"):
        assert not pulls.awaits_review(pull(), settled)


def test_drafts_held_pulls_and_forks_are_left_alone() -> None:
    assert not pulls.awaits_review(pull(draft=True), "")
    assert not pulls.awaits_review(pull(labels=("hold",)), "")
    assert not pulls.awaits_review(pull(from_fork=True), "")


def test_ticket_attempts_are_reviewed_inside_their_attempt() -> None:
    assert not pulls.awaits_review(pull("agent/17-a2"), "")


def test_from_gh_reads_the_list_fields() -> None:
    item: jsonv.JSON = {
        "number": 20,
        "title": "Allow read tools",
        "headRefName": "settings/agent-read-tools",
        "headRefOid": "cd2ee9a",
        "isDraft": False,
        "isCrossRepository": False,
        "labels": [{"name": "hold"}],
    }
    assert pulls.from_gh(item) == pulls.OpenPull(
        20,
        "Allow read tools",
        "settings/agent-read-tools",
        "cd2ee9a",
        False,
        False,
        frozenset({"hold"}),
    )


def test_review_description_counts_blocking_findings() -> None:
    assert pulls.review_description(0) == "No blocking findings"
    assert pulls.review_description(2) == "2 blocking finding(s); see the review comment"
