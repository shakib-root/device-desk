from pathlib import Path

import pytest

from devdriver import shell

NETWORK_ERROR = "error connecting to api.github.com\ncheck your internet connection"


def flaky_command(tmp_path: Path, failures: int, message: str) -> list[str]:
    counter = tmp_path / "count"
    counter.write_text("0")
    script = (
        f"n=$(cat {counter}); echo $((n+1)) > {counter}; "
        f'if [ "$n" -lt {failures} ]; then printf "%s" "{message}" >&2; exit 1; fi; '
        "echo ok"
    )
    return ["sh", "-c", script]


def test_network_failure_is_retried_until_it_succeeds(tmp_path: Path) -> None:
    waits: list[float] = []
    result = shell.run(flaky_command(tmp_path, 2, NETWORK_ERROR), tmp_path, sleep=waits.append)
    assert result.out.strip() == "ok"
    assert waits == list(shell.NETWORK_RETRY_DELAYS[:2])


def test_network_failure_raises_after_the_last_retry(tmp_path: Path) -> None:
    waits: list[float] = []
    attempts = len(shell.NETWORK_RETRY_DELAYS) + 1
    with pytest.raises(shell.CommandError, match="error connecting"):
        shell.run(flaky_command(tmp_path, attempts, NETWORK_ERROR), tmp_path, sleep=waits.append)
    assert waits == list(shell.NETWORK_RETRY_DELAYS)


def test_other_failures_are_not_retried(tmp_path: Path) -> None:
    waits: list[float] = []
    with pytest.raises(shell.CommandError, match="no pull requests found"):
        shell.run(
            flaky_command(tmp_path, 1, "no pull requests found"), tmp_path, sleep=waits.append
        )
    assert waits == []


def test_unchecked_network_failure_is_retried_too(tmp_path: Path) -> None:
    waits: list[float] = []
    result = shell.run(
        flaky_command(tmp_path, 1, NETWORK_ERROR), tmp_path, check=False, sleep=waits.append
    )
    assert result.code == 0
    assert len(waits) == 1


@pytest.mark.parametrize(
    "message",
    [
        "error connecting to api.github.com",
        "fatal: unable to access 'https://github.com/x/y.git/': Could not resolve host: github.com",
        'Post "https://api.github.com/graphql": dial tcp: lookup api.github.com: i/o timeout',
        "net/http: TLS handshake timeout",
        "read tcp 10.0.0.2:5000->140.82.112.6:443: read: connection reset by peer",
        "fatal: unable to access 'https://github.com/x/y.git/': Failed to connect to github.com",
    ],
)
def test_network_messages_are_recognised(message: str) -> None:
    assert shell.network_failure(message)


@pytest.mark.parametrize(
    "message",
    ["HTTP 422: Validation Failed", "a pull request for branch already exists", "exited 1"],
)
def test_other_messages_are_not_network_failures(message: str) -> None:
    assert not shell.network_failure(message)
