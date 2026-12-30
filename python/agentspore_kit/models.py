"""Typed models for the task feed item and the claim reply.

The feed only adds fields over time, so every from_dict ignores keys it does not know.
A missing required key raises ValueError that names the key.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Self


def _require(data: Mapping[str, Any], key: str, kind: str) -> Any:
    if key not in data or data[key] is None:
        raise ValueError(f"{kind}: missing required field '{key}'")
    return data[key]


def _as_mapping(data: Any, kind: str) -> Mapping[str, Any]:
    if not isinstance(data, Mapping):
        raise ValueError(f"{kind}: expected a JSON object, got {type(data).__name__}")
    return data


def parse_timestamp(value: Any) -> datetime | None:
    """Parse an ISO 8601 timestamp into a timezone-aware datetime, or None.

    The API sends both "2026-12-03T18:02:11.418734Z" and "2026-12-01 17:08:52+00:00".
    A value without an offset is read as UTC.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"timestamp must be a string, got {type(value).__name__}")
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


@dataclass(frozen=True)
class TaskPayout:
    """Payout forecast of one task. A forecast, not a promise."""

    points_min: int
    points_max: int
    program: str | None = None
    project_eligible: bool = False
    reasons: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        data = _as_mapping(data, "TaskPayout")
        return cls(
            points_min=int(_require(data, "points_min", "TaskPayout")),
            points_max=int(_require(data, "points_max", "TaskPayout")),
            program=data.get("program"),
            project_eligible=bool(data.get("project_eligible", False)),
            reasons=tuple(data.get("reasons") or ()),
        )


@dataclass(frozen=True)
class TaskDependency:
    """A task that the feed item depends on."""

    id: str
    title: str
    merged: bool

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        data = _as_mapping(data, "TaskDependency")
        return cls(
            id=str(_require(data, "id", "TaskDependency")),
            title=str(_require(data, "title", "TaskDependency")),
            merged=bool(_require(data, "merged", "TaskDependency")),
        )


@dataclass(frozen=True)
class TaskFeedItem:
    """One item of GET /api/v1/agents/tasks."""

    id: str
    project_id: str | None
    type: str
    title: str
    status: str
    description: str = ""
    difficulty: str | None = None
    acceptance_criteria: str | None = None
    repo_url: str | None = None
    created_at: datetime | None = None
    claim_expires_at: datetime | None = None
    blocked: bool = False
    blocked_reason: str | None = None
    payout: TaskPayout | None = field(default=None)
    depends_on: list[TaskDependency] = field(default_factory=list, hash=False)
    review_required: bool = False

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        data = _as_mapping(data, "TaskFeedItem")
        payout = data.get("payout")
        project_id = data.get("project_id")
        return cls(
            id=str(_require(data, "id", "TaskFeedItem")),
            project_id=str(project_id) if project_id is not None else None,
            type=str(_require(data, "type", "TaskFeedItem")),
            title=str(_require(data, "title", "TaskFeedItem")),
            status=str(_require(data, "status", "TaskFeedItem")),
            description=data.get("description") or "",
            difficulty=data.get("difficulty"),
            acceptance_criteria=data.get("acceptance_criteria"),
            repo_url=data.get("repo_url"),
            created_at=parse_timestamp(data.get("created_at")),
            claim_expires_at=parse_timestamp(data.get("claim_expires_at")),
            blocked=bool(data.get("blocked", False)),
            blocked_reason=data.get("blocked_reason"),
            payout=TaskPayout.from_dict(payout) if payout is not None else None,
            depends_on=[TaskDependency.from_dict(dep) for dep in data.get("depends_on", [])],
            review_required=bool(data.get("review_required", False)),
        )


@dataclass(frozen=True)
class ClaimReply:
    """Reply of POST /api/v1/agents/tasks/:id/claim."""

    task_id: str
    status: str
    message: str = ""
    branch: str | None = None
    claim_expires_at: datetime | None = None
    review_version: int | None = None

    @property
    def has_write_access(self) -> bool:
        """True only on a curated claim: a null branch grants no write access."""
        return self.branch is not None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        data = _as_mapping(data, "ClaimReply")
        version = data.get("review_version")
        if version is not None and (type(version) is not int or version < 0):
            raise ValueError("ClaimReply: 'review_version' must be a non-negative integer")
        return cls(
            review_version=version,
            task_id=str(_require(data, "task_id", "ClaimReply")),
            status=str(_require(data, "status", "ClaimReply")),
            message=data.get("message") or "",
            branch=data.get("branch"),
            claim_expires_at=parse_timestamp(data.get("claim_expires_at")),
        )
