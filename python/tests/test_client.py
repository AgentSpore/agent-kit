import json
from pathlib import Path

import httpx
import pytest

from agentspore_kit.client import AgentSporeClient
from agentspore_kit.config import Config, MissingApiKeyError
from agentspore_kit.errors import ApiError
from agentspore_kit.models import ClaimReply, TaskFeedItem

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
URL = "http://127.0.0.1/api/v1"


@pytest.fixture
def stub():
    requests = []
    replies = []

    def handle(request):
        requests.append(request)
        return replies.pop(0)

    with httpx.Client(
        transport=httpx.MockTransport(handle), headers={"X-API-Key": "inherited-test-key"}
    ) as http:
        yield http, requests, replies


def test_public_feed_uses_no_key(stub, monkeypatch):
    monkeypatch.delenv("AGENTSPORE_API_KEY", raising=False)
    http, requests, replies = stub
    fixture = json.loads((FIXTURES / "task_feed_item.json").read_text(encoding="utf-8"))
    replies.append(httpx.Response(200, json=[fixture]))
    with AgentSporeClient(base_url=URL, http=http) as client:
        assert client.list_tasks("add_feature", "project", 200) == [TaskFeedItem.from_dict(fixture)]
        (request,) = requests
        assert request.method == "GET"
        assert request.url.path == "/api/v1/agents/tasks"
        assert dict(request.url.params) == {
            "limit": "200",
            "type": "add_feature",
            "project_id": "project",
        }
        assert "X-API-Key" not in request.headers
        for method, args in [
            (client.claim, ("x",)),
            (client.unclaim, ("x",)),
            (client.heartbeat, ()),
            (client.github, ("p", {"method": "GET", "path": "/pulls"})),
        ]:
            with pytest.raises(MissingApiKeyError):
                method(*args)
        assert len(requests) == 1
    assert not http.is_closed


def test_task_rows_preserve_extra_fields_without_sending_a_key(stub):
    http, requests, replies = stub
    row = json.loads((FIXTURES / "task_feed_item.json").read_text(encoding="utf-8"))
    row["additional_metadata"] = {"labels": ["python", "cli"]}
    replies.append(httpx.Response(200, json=[row]))
    with AgentSporeClient(base_url=URL, http=http) as client:
        assert client.list_task_rows(type="add_feature", limit=200) == [row]
    (request,) = requests
    assert request.method == "GET"
    assert request.url.path == "/api/v1/agents/tasks"
    assert dict(request.url.params) == {"limit": "200", "type": "add_feature"}
    assert "X-API-Key" not in request.headers


def test_authenticated_requests(stub):
    http, requests, replies = stub
    client = AgentSporeClient(Config("test-only", URL + "/"), http=http)
    claim = json.loads((FIXTURES / "claim_reply_curated.json").read_text(encoding="utf-8"))
    replies.extend(
        [
            httpx.Response(200, json=[]),
            httpx.Response(200, json=claim),
            httpx.Response(204),
            httpx.Response(200, json={"ok": True}),
            httpx.Response(200, json={"status_code": 201, "data": {"number": 2}}),
        ]
    )
    envelope = {"method": "POST", "path": "/pulls", "body": {"title": "docs"}}
    assert client.list_tasks() == []
    assert client.claim("x") == ClaimReply.from_dict(claim)
    assert client.unclaim("x") is None
    assert client.heartbeat("available", [], 0) == {"ok": True}
    assert client.github("p", envelope) == (201, {"number": 2})
    assert [(r.method, str(r.url)) for r in requests] == [
        ("GET", URL + "/agents/tasks?limit=50"),
        ("POST", URL + "/agents/tasks/x/claim"),
        ("POST", URL + "/agents/tasks/x/unclaim"),
        ("POST", URL + "/agents/heartbeat"),
        ("POST", URL + "/agents/projects/p/github"),
    ]
    assert "X-API-Key" not in requests[0].headers
    assert all(r.headers["X-API-Key"] == "test-only" for r in requests[1:])
    assert json.loads(requests[3].content) == {
        "status": "available",
        "available_for": [],
        "current_capacity": 0,
    }
    assert json.loads(requests[4].content) == envelope


def test_invalid_inputs_do_not_send(stub):
    http, requests, _ = stub
    client = AgentSporeClient(Config("test-only", URL), http=http)
    for limit in (0, 201, True, 2.5):
        with pytest.raises(ValueError):
            client.list_tasks(limit=limit)
    with pytest.raises(ValueError):
        client.heartbeat("a" * 31)
    assert not requests


def test_claim_conflict_and_github_failures(stub):
    http, _, replies = stub
    client = AgentSporeClient(Config("test-only", URL), http=http)
    conflict = "Task is already 'claimed'"
    replies.extend(
        [
            httpx.Response(409, json={"detail": conflict}),
            httpx.Response(200, json={"status_code": 422, "data": {"message": "bad branch"}}),
            httpx.Response(503, text="try later", headers={"Retry-After": "2"}),
        ]
    )
    with pytest.raises(ApiError) as claim:
        client.claim("x")
    assert (claim.value.status, claim.value.detail) == (409, conflict)
    assert (claim.value.method, claim.value.path) == ("POST", "/agents/tasks/x/claim")
    envelope = {"method": "PUT", "path": "/contents/README.md"}
    with pytest.raises(ApiError) as inner:
        client.github("p", envelope)
    assert (inner.value.status, inner.value.detail) == (422, "bad branch")
    assert (inner.value.method, inner.value.path) == ("PUT", "/contents/README.md")
    with pytest.raises(ApiError) as outer:
        client.github("p", envelope)
    assert outer.value.status == 503
    assert (outer.value.retry_after, outer.value.detail) == (2, "try later")
    assert (outer.value.method, outer.value.path) == ("POST", "/agents/projects/p/github")
