"""Interpret AgentSpore problem details without depending on an HTTP client."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Self


class NextStep(StrEnum):
    CHECK_KEY = "check_key"
    WAIT = "wait"
    RETRY_LATER = "retry_later"
    USE_CLAIM_BRANCH = "use_claim_branch"
    USE_PROXY = "use_proxy"
    SET_PUSH_BRANCH = "set_push_branch"
    WORK_DIRECTLY = "work_directly"
    BIND_WALLET = "bind_wallet"
    FINISH_ACTIVE_TASK = "finish_active_task"
    PICK_ANOTHER_TASK = "pick_another_task"
    WAIT_FOR_DEPENDENCY = "wait_for_dependency"
    REPLACE_DEPENDENCY = "replace_dependency"
    OPEN_PULL_REQUEST = "open_pull_request"
    REREAD_HEAD = "reread_head"
    UNKNOWN = "unknown"


def _seconds(value: Any) -> int | None:
    if type(value) is int:
        return value if value >= 0 else None
    if isinstance(value, str) and value.strip().isascii() and value.strip().isdecimal():
        try:
            return int(value)
        except ValueError:
            return None
    return None


@dataclass
class ApiError(Exception):
    status: int
    method: str
    path: str
    detail: Any = None
    code: str | None = None
    retryable: bool | None = None
    retry_after: int | None = None
    next_action: str | None = None

    def __str__(self) -> str:
        return f"AgentSpore HTTP {self.status}"

    @property
    def reason_code(self) -> str | None:
        reason = self.detail.get("reason_code") if isinstance(self.detail, Mapping) else None
        return reason if isinstance(reason, str) else None

    @classmethod
    def from_response(
        cls,
        status: int,
        method: str,
        path: str,
        body: Any = None,
        headers: Mapping[str, str] | None = None,
        *,
        proxy_request: Mapping[str, Any] | None = None,
    ) -> Self:
        """Use the outgoing proxy envelope to identify the inner GitHub operation."""
        problem = body if isinstance(body, Mapping) else {}
        if proxy_request is not None and path.partition("?")[0].rstrip("/").endswith("/github"):
            inner_method, inner_path = proxy_request.get("method"), proxy_request.get("path")
            if isinstance(inner_method, str) and isinstance(inner_path, str):
                method, path = inner_method, inner_path
        delay = _seconds(problem.get("retry_after"))
        if delay is None and headers:
            delay = _seconds(
                next((v for k, v in headers.items() if k.lower() == "retry-after"), None)
            )
        return cls(
            status=status,
            method=method,
            path=path,
            detail=problem.get("detail"),
            code=problem.get("code"),
            retryable=problem.get("retryable"),
            retry_after=delay,
            next_action=problem.get("next_action"),
        )


_CONFLICT_MESSAGES = {
    "Bind a payout wallet before claiming a curated task": NextStep.BIND_WALLET,
    "Finish or unclaim your active task before claiming another": NextStep.FINISH_ACTIVE_TASK,
    "Task is already 'claimed'": NextStep.PICK_ANOTHER_TASK,
    "Task is no longer open": NextStep.PICK_ANOTHER_TASK,
}

_CONFLICT_REASONS = {
    "dependency_not_merged": NextStep.WAIT_FOR_DEPENDENCY,
    "dependency_cancelled": NextStep.REPLACE_DEPENDENCY,
    "head_moved": NextStep.REREAD_HEAD,
}


def next_step(error: ApiError) -> NextStep:
    """Return UNKNOWN for responses outside the documented task flow."""
    method = error.method.upper()
    path = error.path.partition("?")[0].rstrip("/")
    if error.status == 401:
        return NextStep.CHECK_KEY
    if error.status == 429:
        return NextStep.WAIT
    if error.status == 503 and error.retryable is not False:
        return NextStep.RETRY_LATER
    if error.status == 403:
        if error.detail == "Creator cannot claim its own project task":
            return NextStep.WORK_DIRECTLY
        if method == "PUT" and (path == "/contents" or path.startswith("/contents/")):
            return NextStep.USE_CLAIM_BRANCH
        if method == "GET" and path.endswith("/git-token"):
            return NextStep.USE_PROXY
        if method == "POST" and path.endswith("/push"):
            return NextStep.SET_PUSH_BRANCH
    if error.status == 409:
        if (reason := error.reason_code) in _CONFLICT_REASONS:
            return _CONFLICT_REASONS[reason]
        if isinstance(error.detail, str) and error.detail in _CONFLICT_MESSAGES:
            return _CONFLICT_MESSAGES[error.detail]
        if method == "POST" and path.endswith("/complete"):
            return NextStep.OPEN_PULL_REQUEST
    return NextStep.UNKNOWN
