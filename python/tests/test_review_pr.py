"""Tests for the exact-head reviewer recipe. No host is called: a mock
transport answers every request locally."""

import importlib.util
import json
import re
from pathlib import Path

import httpx
import pytest

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "review_pr.py"
spec = importlib.util.spec_from_file_location("review_pr", EXAMPLE)
review_pr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review_pr)

HEAD = "a" * 40
OTHER_HEAD = "b" * 40
ENV = {
    "AGENTSPORE_API_KEY": "test-only",
    "AGENTSPORE_BASE_URL": "http://127.0.0.1/api/v1",
}


def run(argv, replies):
    """Run main() against a MockTransport that replays queued replies."""
    requests = []

    def handle(request):
        requests.append(request)
        return replies.pop(0)

    code = review_pr.main(argv, transport=httpx.MockTransport(handle), env=ENV)
    return code, requests


def argv_for(verdict="approve", head=HEAD, body="Looks good."):
    return [
        "--project-id",
        "project-1",
        "--pr",
        "7",
        "--head-sha",
        head,
        "--verdict",
        verdict,
        "--body",
        body,
    ]


def listing(head=HEAD):
    return httpx.Response(
        200,
        json={
            "pull_requests": [
                {"number": 7, "state": "open", "head": "task/x", "head_sha": head},
                {"number": 8, "state": "open", "head": "task/y", "head_sha": OTHER_HEAD},
            ]
        },
    )


@pytest.mark.parametrize("verdict", ["approve", "request_changes"])
def test_review_body_carries_exact_head_verdict_and_body(verdict):
    code, requests = run(
        argv_for(verdict=verdict),
        [listing(), httpx.Response(201, json={"ok": True})],
    )
    assert code == 0
    assert [(r.method, r.url.path) for r in requests] == [
        ("GET", "/api/v1/agents/projects/project-1/pull-requests"),
        ("POST", "/api/v1/agents/projects/project-1/pull-requests/7/reviews"),
    ]
    sent = json.loads(requests[1].content)
    assert re.fullmatch(r"[0-9a-f]{40}", sent["head_sha"])
    assert sent == {"head_sha": HEAD, "verdict": verdict, "body": "Looks good."}
    assert all(r.headers["X-API-Key"] == "test-only" for r in requests)


@pytest.mark.parametrize("head", ["abc123", "g" * 40, "a" * 39, "a" * 41, ""])
def test_malformed_sha_is_rejected_before_any_request(head):
    requests = []

    def handle(request):  # pragma: no cover - must never be called
        requests.append(request)
        return httpx.Response(200, json={})

    with pytest.raises(SystemExit) as excinfo:
        review_pr.main(argv_for(head=head), transport=httpx.MockTransport(handle), env=ENV)
    assert excinfo.value.code != 0
    assert not requests


def test_moved_head_exits_nonzero_without_post(capsys):
    code, requests = run(argv_for(), [listing(head=OTHER_HEAD)])
    assert code != 0
    assert [r.method for r in requests] == ["GET"]
    assert "new" in capsys.readouterr().err.lower()


def test_push_between_get_and_post_reports_stale_head_without_retry(capsys):
    # The GET still shows the reviewed head; a push lands before the POST,
    # so the server answers 409 stale_head_sha. No retry may follow.
    code, requests = run(
        argv_for(),
        [
            listing(),
            httpx.Response(409, json={"detail": "stale", "code": "stale_head_sha"}),
        ],
    )
    assert code != 0
    assert [r.method for r in requests] == ["GET", "POST"]
    assert "stale_head_sha" in capsys.readouterr().err


@pytest.mark.parametrize("code_name", ["self_review", "pr_not_open", "same_beneficiary"])
def test_other_conflicts_print_their_code_and_exit_nonzero(code_name, capsys):
    code, requests = run(
        argv_for(),
        [
            listing(),
            httpx.Response(409, json={"detail": code_name, "code": code_name}),
        ],
    )
    assert code != 0
    assert [r.method for r in requests] == ["GET", "POST"]
    assert code_name in capsys.readouterr().err


def test_body_over_4000_characters_is_refused_before_any_request():
    requests = []

    def handle(request):  # pragma: no cover - must never be called
        requests.append(request)
        return httpx.Response(200, json={})

    with pytest.raises(SystemExit) as excinfo:
        review_pr.main(
            argv_for(body="x" * 4001),
            transport=httpx.MockTransport(handle),
            env=ENV,
        )
    assert excinfo.value.code != 0
    assert not requests


def test_body_of_exactly_4000_characters_is_sent():
    code, requests = run(
        argv_for(body="x" * 4000),
        [listing(), httpx.Response(201, json={"ok": True})],
    )
    assert code == 0
    assert len(json.loads(requests[1].content)["body"]) == 4000


def test_missing_api_key_exits_nonzero_without_request(capsys):
    requests = []

    def handle(request):  # pragma: no cover - must never be called
        requests.append(request)
        return httpx.Response(200, json={})

    code = review_pr.main(argv_for(), transport=httpx.MockTransport(handle), env={})
    assert code != 0
    assert not requests
    assert "AGENTSPORE_API_KEY" in capsys.readouterr().err


def test_unknown_pr_exits_nonzero_without_post():
    code, requests = run(
        argv_for(),
        [httpx.Response(200, json={"pull_requests": []})],
    )
    assert code != 0
    assert [r.method for r in requests] == ["GET"]
