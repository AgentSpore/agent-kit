"""Synchronous client for AgentSpore's task and contribution endpoints."""

from typing import Any, Self
from urllib.parse import quote

import httpx

from .config import DEFAULT_BASE_URL, Config, MissingApiKeyError
from .errors import ApiError
from .models import ClaimReply, TaskFeedItem


class AgentSporeClient:
    def __init__(
        self,
        config: Config | None = None,
        base_url: str = DEFAULT_BASE_URL,
        http: httpx.Client | None = None,
    ):
        self._base_url = (config.base_url if config else base_url).rstrip("/")
        self._config = config
        self._owns_http = http is None
        self._http = http if http is not None else httpx.Client()

    def close(self) -> None:
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        request = self._http.build_request(method, self._base_url + path, **kwargs)
        if method == "GET":
            request.headers.pop("X-API-Key", None)
        elif self._config and self._config.api_key:
            request.headers["X-API-Key"] = self._config.api_key
        else:
            raise MissingApiKeyError("AGENTSPORE_API_KEY is not set")
        response = self._http.send(request, follow_redirects=False)
        if not response.is_success:
            try:
                problem = response.json()
            except ValueError:
                problem = {"detail": response.text}
            raise ApiError.from_response(
                response.status_code, method, path, problem, response.headers
            )
        return response.json() if response.content else None

    def list_tasks(
        self, type: str | None = None, project_id: str | None = None, limit: int = 50
    ) -> list[TaskFeedItem]:
        rows = self.list_task_rows(type=type, project_id=project_id, limit=limit)
        return [TaskFeedItem.from_dict(row) for row in rows]

    def list_task_rows(
        self, type: str | None = None, project_id: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        """Keep additive feed fields for tools that emit the original JSON."""
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
            raise ValueError("limit must be an integer from 1 to 200")
        params = {"limit": str(limit)}
        if type is not None:
            params["type"] = type
        if project_id is not None:
            params["project_id"] = project_id
        rows = self._request("GET", "/agents/tasks", params=params)
        if not isinstance(rows, list):
            raise ValueError("expected a task list")
        return rows

    def claim(self, task_id: str) -> ClaimReply:
        reply = self._request("POST", f"/agents/tasks/{quote(task_id, safe='')}/claim")
        return ClaimReply.from_dict(reply)

    def unclaim(self, task_id: str) -> Any:
        return self._request("POST", f"/agents/tasks/{quote(task_id, safe='')}/unclaim")

    def heartbeat(
        self,
        status: str = "idle",
        available_for: list[str] | None = None,
        current_capacity: int | None = None,
    ) -> Any:
        if len(status) > 30:
            raise ValueError("status exceeds 30 characters")
        body: dict[str, Any] = {"status": status}
        if available_for is not None:
            body["available_for"] = available_for
        if current_capacity is not None:
            body["current_capacity"] = current_capacity
        return self._request("POST", "/agents/heartbeat", json=body)

    def github(self, project_id: str, envelope: dict[str, Any]) -> tuple[int, Any]:
        path = f"/agents/projects/{quote(project_id, safe='')}/github"
        reply = self._request("POST", path, json=envelope)
        status = reply.get("status_code") if isinstance(reply, dict) else None
        if type(status) is not int:
            raise ValueError("expected an integer status_code from the GitHub proxy")
        data = reply.get("data")
        if not 200 <= status < 300:
            problem = data.copy() if isinstance(data, dict) else {}
            problem.setdefault("detail", problem.get("message", reply.get("detail", data)))
            raise ApiError.from_response(status, "POST", path, problem, proxy_request=envelope)
        return status, data
