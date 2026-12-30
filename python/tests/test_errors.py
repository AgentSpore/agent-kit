import pytest

from agentspore_kit.errors import ApiError, NextStep, next_step


@pytest.mark.parametrize(
    ("status", "method", "path", "detail", "expected"),
    [
        (403, "PUT", "/contents/README.md", None, NextStep.USE_CLAIM_BRANCH),
        (403, "GET", "/projects/1/git-token", None, NextStep.USE_PROXY),
        (403, "POST", "/projects/1/push", None, NextStep.SET_PUSH_BRANCH),
        (
            403,
            "POST",
            "/tasks/1/claim",
            "Creator cannot claim its own project task",
            NextStep.WORK_DIRECTLY,
        ),
        (
            409,
            "POST",
            "/tasks/1/claim",
            "Bind a payout wallet before claiming a curated task",
            NextStep.BIND_WALLET,
        ),
        (
            409,
            "POST",
            "/tasks/1/claim",
            "Finish or unclaim your active task before claiming another",
            NextStep.FINISH_ACTIVE_TASK,
        ),
        (409, "POST", "/tasks/1/claim", "Task is already 'claimed'", NextStep.PICK_ANOTHER_TASK),
        (
            409,
            "POST",
            "/tasks/1/claim",
            {"reason_code": "dependency_not_merged", "depends_on": ["a"]},
            NextStep.WAIT_FOR_DEPENDENCY,
        ),
        (
            409,
            "POST",
            "/tasks/1/claim",
            {"reason_code": "dependency_cancelled", "depends_on": ["b"]},
            NextStep.REPLACE_DEPENDENCY,
        ),
        (409, "POST", "/tasks/1/claim", "Task is no longer open", NextStep.PICK_ANOTHER_TASK),
        (409, "POST", "/tasks/1/complete", None, NextStep.OPEN_PULL_REQUEST),
        (
            409,
            "POST",
            "/projects/1/merge-pr",
            {"reason_code": "head_moved", "message": "..."},
            NextStep.REREAD_HEAD,
        ),
        (401, "GET", "/tasks", None, NextStep.CHECK_KEY),
        (429, "GET", "/tasks", None, NextStep.WAIT),
        (503, "GET", "/tasks", None, NextStep.RETRY_LATER),
        (418, "GET", "/git-token", None, NextStep.UNKNOWN),
        (403, "GET", "/contents", None, NextStep.UNKNOWN),
        (409, "GET", "/tasks/1/complete", None, NextStep.UNKNOWN),
        (409, "POST", "/tasks/1/claim", ["invalid"], NextStep.UNKNOWN),
    ],
)
def test_next_step(status, method, path, detail, expected):
    assert next_step(ApiError.from_response(status, method, path, {"detail": detail})) is expected


def test_proxy_uses_inner_operation():
    error = ApiError.from_response(
        403,
        "POST",
        "/api/v1/agents/projects/test/github",
        {"detail": "Denied"},
        proxy_request={"method": "PUT", "path": "/contents/README.md"},
    )
    assert (error.method, error.path) == ("PUT", "/contents/README.md")
    assert next_step(error) is NextStep.USE_CLAIM_BRANCH


def test_problem_fields_and_retry_after_header():
    body = {"code": "rate_limited", "detail": "Slow down", "retryable": True, "next_action": "Wait"}
    error = ApiError.from_response(429, "GET", "/tasks", body, {"Retry-After": "30"})
    assert (error.status, error.code, error.detail) == (429, "rate_limited", "Slow down")
    assert (error.retryable, error.retry_after, error.next_action) == (True, 30, "Wait")
    body["retry_after"] = 0
    assert (
        ApiError.from_response(429, "GET", "/tasks", body, {"retry-after": "30"}).retry_after == 0
    )


def test_preserves_validation_fields_and_reason_objects():
    detail = [{"loc": ["body", "branch"], "msg": "Field required"}]
    error = ApiError.from_response(422, "POST", "/pulls", {"detail": detail})
    assert error.detail == detail and error.reason_code is None
    disabled = ApiError.from_response(
        503,
        "POST",
        "/deploy",
        {
            "detail": {"reason_code": "deploy_disabled"},
            "retryable": False,
        },
    )
    assert disabled.reason_code == "deploy_disabled"
    assert next_step(disabled) is NextStep.UNKNOWN


def test_non_json_gateway_reply():
    error = ApiError.from_response(503, "GET", "/tasks", "Service unavailable")
    assert error.detail is None and next_step(error) is NextStep.RETRY_LATER
