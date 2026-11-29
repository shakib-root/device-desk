from pathlib import Path

from devdriver import records


def test_state_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    state = records.load_state(path)
    state.set_failures(4, 2)
    state.persona_round = "2026-12-03"
    records.save_state(path, state)
    again = records.load_state(path)
    assert again.failures_for(4) == 2
    assert again.failures_for(5) == 0
    assert again.persona_round == "2026-12-03"
    assert again.last_wrapped


def test_status_and_corrections_append_rows(tmp_path: Path) -> None:
    status = tmp_path / "run-status.md"
    records.status_row(status, "#2", "1", "start", "a | b")
    records.status_row(status, "#2", "1", "done", "ok")
    lines = status.read_text().splitlines()
    assert lines[-2].count("|") == 10
    assert "a / b" in lines[-2]
    corrections = tmp_path / "corrections.md"
    records.correction(corrections, "#2", "Left files uncommitted", "prompt")
    assert corrections.read_text().splitlines()[-1].endswith("| prompt |")
