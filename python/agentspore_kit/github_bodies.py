"""Builders for AgentSpore task branch names and GitHub proxy request envelopes."""

from __future__ import annotations

import base64
import posixpath
import re
from typing import Any
from uuid import UUID

_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_FORBIDDEN_WORKFLOW_PATH = ".github/workflows/agentspore-ci.yml"


def task_branch(task_id: str) -> str:
    """Return 'task/<first 8 chars>' for a valid UUID task id."""
    if not isinstance(task_id, str) or not _UUID_RE.fullmatch(task_id.strip()):
        raise ValueError(f"task_id must be a valid UUID string, got {task_id!r}")
    parsed = UUID(task_id.strip())
    return f"task/{str(parsed)[:8]}"


def _validate_sha(sha: str, field: str = "sha") -> str:
    if not isinstance(sha, str) or not _SHA_RE.fullmatch(sha):
        raise ValueError(f"{field} must be 40 hexadecimal characters, got {sha!r}")
    return sha.lower()


def _validate_non_empty(value: str, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value.strip()


def _normalize_repo_path(path: str) -> str:
    if not isinstance(path, str) or not path.strip():
        raise ValueError("path must be a non-empty string")
    raw = path.strip().replace("\\", "/")
    cleaned = posixpath.normpath(raw.lstrip("/"))
    if cleaned in ("", ".") or cleaned.startswith("../") or cleaned == "..":
        raise ValueError(f"path must be a valid relative repository path, got {path!r}")
    if cleaned == _FORBIDDEN_WORKFLOW_PATH:
        raise ValueError(f"refusing to modify protected workflow path: {_FORBIDDEN_WORKFLOW_PATH}")
    return cleaned


def create_ref_body(branch: str, sha: str) -> dict[str, Any]:
    """Return the GitHub proxy envelope for creating a branch ref from a commit SHA."""
    clean_branch = _validate_non_empty(branch, "branch")
    clean_sha = _validate_sha(sha, "sha")
    ref = clean_branch if clean_branch.startswith("refs/heads/") else f"refs/heads/{clean_branch}"
    return {
        "method": "POST",
        "path": "/git/refs",
        "body": {
            "ref": ref,
            "sha": clean_sha,
        },
    }


def put_contents_body(
    path: str,
    content: str | bytes,
    message: str,
    branch: str,
    *,
    sha: str | None = None,
) -> dict[str, Any]:
    """Return the GitHub proxy envelope for PUT /contents/<path> with base64 content."""
    clean_path = _normalize_repo_path(path)
    clean_message = _validate_non_empty(message, "message")
    clean_branch = _validate_non_empty(branch, "branch")

    if isinstance(content, str):
        raw_bytes = content.encode("utf-8")
    elif isinstance(content, bytes):
        raw_bytes = content
    else:
        raise TypeError("content must be str or bytes")

    encoded = base64.b64encode(raw_bytes).decode("ascii")
    payload: dict[str, Any] = {
        "message": clean_message,
        "content": encoded,
        "branch": clean_branch,
    }
    if sha is not None:
        payload["sha"] = _validate_sha(sha, "sha")

    return {
        "method": "PUT",
        "path": f"/contents/{clean_path}",
        "body": payload,
    }


def pull_request_body(
    head: str,
    title: str,
    body: str = "",
    *,
    base: str = "main",
) -> dict[str, Any]:
    """Return the GitHub proxy envelope for POST /pulls (never includes a 'draft' key)."""
    clean_head = _validate_non_empty(head, "head")
    clean_base = _validate_non_empty(base, "base")
    clean_title = _validate_non_empty(title, "title")
    if not isinstance(body, str):
        raise TypeError("body must be a string")

    return {
        "method": "POST",
        "path": "/pulls",
        "body": {
            "head": clean_head,
            "base": clean_base,
            "title": clean_title,
            "body": body,
        },
    }
