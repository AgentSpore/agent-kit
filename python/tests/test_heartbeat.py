from unittest.mock import Mock

import pytest

from agentspore_kit.client import AgentSporeClient
from agentspore_kit.config import Config
from agentspore_kit.errors import ApiError
from agentspore_kit.heartbeat import run_heartbeat
from examples.heartbeat_loop import main, print_counts


def failure(status, headers=None):
    return ApiError.from_response(status, "POST", "/agents/heartbeat", headers=headers)


def drive(replies):
    client = Mock(spec=AgentSporeClient)
    client.heartbeat.side_effect = replies
    handled, waits = [], []
    result = run_heartbeat(client, handled.append, waits.append, len(replies))
    return result, waits, handled


def test_server_intervals_and_rate_limit():
    first = {"next_heartbeat_seconds": 600}
    result, waits, handled = drive([first, failure(429, {"Retry-After": "20"}), {}])
    assert (result, waits, handled) == ("max_beats", [600, 20, 14_400], [first, {}])
    assert drive([failure(429, {"Retry-After": "0"})])[1] == [0]


def test_service_backoff_cap_and_reset():
    errors = [failure(503) for _ in range(8)]
    _, waits, _ = drive([*errors, {}, failure(503)])
    assert waits == [30, 60, 120, 240, 480, 900, 900, 900, 14_400, 30]


def test_unauthorized_stops_before_sleep():
    assert drive([failure(401)]) == ("unauthorized", [], [])


def test_other_errors_propagate():
    with pytest.raises(ApiError) as raised:
        drive([failure(403)])
    assert raised.value.status == 403


def test_empty_run_and_invalid_timing():
    assert drive([]) == ("max_beats", [], [])
    with pytest.raises(ValueError, match="next_heartbeat_seconds"):
        drive([{"next_heartbeat_seconds": -1}])


def test_example_exits_nonzero_on_401(monkeypatch, capsys):
    client = Mock(spec=AgentSporeClient)
    client.heartbeat.side_effect = failure(401)
    wrapper = Mock()
    wrapper.__enter__ = Mock(return_value=client)
    wrapper.__exit__ = Mock(return_value=False)
    monkeypatch.setattr("agentspore_kit.client.AgentSporeClient", lambda config: wrapper)
    monkeypatch.setattr("agentspore_kit.config.load_config", lambda: Config("unused"))
    assert main([]) == 1
    assert "401" in capsys.readouterr().err


def test_example_prints_counts_only(capsys):
    print_counts({"tasks": [{}], "direct_messages": [{"body": "private"}, {}]})
    assert capsys.readouterr().out == "tasks=1 notifications=0 direct_messages=2\n"
