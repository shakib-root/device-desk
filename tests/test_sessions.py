import datetime as dt
from pathlib import Path

from devdriver import clock, sessions

ROLE = sessions.Role("implement", "claude-sonnet-5-5", "high", 45, 400)
NOW = dt.datetime(2026, 12, 1, 10, 0, tzinfo=clock.DHAKA)


def test_limit_message_with_epoch() -> None:
    reset = sessions.limit_reset("Claude AI usage limit reached|1796112000", NOW)
    assert reset == dt.datetime.fromtimestamp(1796112000, tz=clock.DHAKA)


def test_limit_message_without_epoch_waits_default() -> None:
    assert sessions.limit_reset("You've hit your usage limit", NOW) == NOW + dt.timedelta(
        minutes=30
    )


def test_hour_limit_waits_until_the_stated_reset() -> None:
    message = "You've hit your 5-hour limit · resets 1:50pm (Asia/Dhaka)"
    assert sessions.limit_reset(message, NOW) == dt.datetime(
        2026, 12, 1, 13, 50, tzinfo=clock.DHAKA
    )


def test_reset_hour_already_past_means_tomorrow() -> None:
    message = "You've hit your 5-hour limit · resets 9am (Asia/Dhaka)"
    assert sessions.limit_reset(message, NOW) == dt.datetime(2026, 12, 2, 9, 0, tzinfo=clock.DHAKA)


def test_reset_in_another_zone_is_converted() -> None:
    message = "You've hit your 5-hour limit · resets 12pm (UTC)"
    assert sessions.limit_reset(message, NOW) == dt.datetime(2026, 12, 1, 18, 0, tzinfo=clock.DHAKA)


def test_weekly_limit_without_a_time_waits_default() -> None:
    assert sessions.limit_reset("You've hit your weekly limit", NOW) == NOW + dt.timedelta(
        minutes=30
    )


def test_hour_limit_session_is_limited_not_failed(tmp_path: Path) -> None:
    out = tmp_path / "review.json"
    out.write_text(
        '{"type":"result","subtype":"success","is_error":true,'
        '"result":"You\'ve hit your 5-hour limit · resets 11:50pm (Asia/Dhaka)",'
        '"terminal_reason":"api_error","session_id":"s"}'
    )
    session = sessions.parse(ROLE, out, tmp_path / "missing.stderr", False, 1.0)
    assert not session.ok
    assert session.limited_until is not None
    assert session.limited_until.astimezone(clock.DHAKA).strftime("%H:%M") == "23:50"


def test_other_errors_are_not_limits() -> None:
    assert sessions.limit_reset("tool failed", NOW) is None


def test_command_carries_routing() -> None:
    args = sessions.command(ROLE, "hi", None, (Path("extra"),))
    assert args[args.index("--model") + 1] == "claude-sonnet-5-5"
    assert args[args.index("--effort") + 1] == "high"
    assert args[args.index("--max-turns") + 1] == "400"
    assert args[args.index("--add-dir") + 1] == "extra"


def test_parse_success(tmp_path: Path) -> None:
    out = tmp_path / "s.json"
    err = tmp_path / "s.stderr"
    out.write_text(
        '{"type":"result","subtype":"success","is_error":false,"result":"done",'
        '"structured_output":{"a":1},"total_cost_usd":0.5,"session_id":"abc",'
        '"usage":{"input_tokens":10,"cache_read_input_tokens":5,"output_tokens":7},'
        '"permission_denials":[{"tool_name":"Bash","tool_input":{"command":"rm -rf /"}}]}'
    )
    err.write_text("")
    result = sessions.parse(ROLE, out, err, timed_out=False, duration=60)
    assert result.ok
    assert result.text == "done"
    assert result.structured == {"a": 1}
    assert result.tokens == 22
    assert result.session_id == "abc"
    assert result.denials
    assert result.denials[0].startswith("Bash")


def test_parse_max_turns_and_timeout(tmp_path: Path) -> None:
    out = tmp_path / "s.json"
    err = tmp_path / "s.stderr"
    out.write_text('{"type":"result","subtype":"error_max_turns","is_error":false}')
    err.write_text("")
    assert sessions.parse(ROLE, out, err, timed_out=False, duration=1).subtype == "error_max_turns"
    out.write_text("")
    timed = sessions.parse(ROLE, out, err, timed_out=True, duration=2700)
    assert not timed.ok
    assert timed.subtype == "timeout"


def test_routing_file_has_every_role() -> None:
    roles = sessions.load_roles(Path(__file__).parents[1] / "scripts" / "model-routing.toml")
    expected = {"implement", "review", "critique", "triage", "product_owner", "retro"}
    expected |= {"persona", "reproduce", "maintain"}
    assert set(roles) == expected
