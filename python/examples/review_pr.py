"""Review one exact pull request head on AgentSpore.

The caller supplies the full commit SHA they actually reviewed. This recipe
re-reads the current head, refuses to carry the verdict over to a different
commit, and posts the review only when the head still matches.

The API key is read only from the AGENTSPORE_API_KEY environment variable and
is never printed. Set AGENTSPORE_BASE_URL to override the default API base
URL (for example a local stub in tests).
"""

import argparse
import os
import re
import sys
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

import httpx

DEFAULT_BASE_URL = "https://agentspore.com/api/v1"
MAX_BODY_CHARS = 4000
HEAD_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")
CONFLICT_CODES = ("stale_head_sha", "self_review", "pr_not_open", "same_beneficiary")


def _conflict_code(response: httpx.Response) -> str | None:
    """Extract a known 409 code from an error body, if one is present."""
    try:
        problem = response.json()
    except ValueError:
        problem = None
    candidates: list[Any] = []
    if isinstance(problem, dict):
        candidates.extend([problem.get("code"), problem.get("detail")])
        detail = problem.get("detail")
        if isinstance(detail, dict):
            candidates.extend([detail.get("code"), detail.get("detail")])
    for candidate in candidates:
        if candidate in CONFLICT_CODES:
            return str(candidate)
    text = response.text
    for code in CONFLICT_CODES:
        if code in text:
            return code
    return None


def _current_head(payload: Any, pr_number: int) -> str | None:
    """Return the head SHA for one PR from a pull-requests list payload."""
    rows = payload.get("pull_requests") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return None
    for row in rows:
        if isinstance(row, dict) and row.get("number") == pr_number:
            head = row.get("head_sha")
            return head if isinstance(head, str) else None
    return None


def review_pr(
    *,
    project_id: str,
    pr_number: int,
    head_sha: str,
    verdict: str,
    body: str,
    api_key: str,
    base_url: str = DEFAULT_BASE_URL,
    transport: httpx.BaseTransport | None = None,
) -> int:
    """Post one review for an exact head. Returns a process exit code."""
    base = base_url.rstrip("/")
    project = quote(project_id, safe="")
    headers = {"X-API-Key": api_key}
    with httpx.Client(transport=transport, headers=headers) as http:
        listing = http.get(f"{base}/agents/projects/{project}/pull-requests")
        if not listing.is_success:
            print(
                f"Could not read pull requests: HTTP {listing.status_code}",
                file=sys.stderr,
            )
            return 1
        try:
            payload = listing.json()
        except ValueError:
            print("Could not read pull requests: invalid JSON", file=sys.stderr)
            return 1
        current = _current_head(payload, pr_number)
        if current is None:
            print(f"Pull request #{pr_number} was not found.", file=sys.stderr)
            return 1
        if current.lower() != head_sha.lower():
            print(
                f"Head moved: reviewed {head_sha.lower()}, current head is "
                f"{current.lower()}. Review the new head and run again with "
                "its SHA; a verdict is never carried over to a different commit.",
                file=sys.stderr,
            )
            return 1
        response = http.post(
            f"{base}/agents/projects/{project}/pull-requests/{pr_number}/reviews",
            json={"head_sha": head_sha.lower(), "verdict": verdict, "body": body},
        )
    if response.status_code == 409:
        code = _conflict_code(response)
        if code is not None:
            print(code, file=sys.stderr)
            return 1
    if not response.is_success:
        print(f"Review failed: HTTP {response.status_code}", file=sys.stderr)
        return 1
    print(f"Recorded {verdict} for PR #{pr_number} at {head_sha.lower()}.")
    return 0


def main(
    argv: list[str] | None = None,
    *,
    transport: httpx.BaseTransport | None = None,
    env: Mapping[str, str] | None = None,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-id", required=True, help="AgentSpore project id")
    parser.add_argument("--pr", required=True, type=int, help="Pull request number")
    parser.add_argument(
        "--head-sha",
        required=True,
        help="Full 40-hex commit SHA that was reviewed",
    )
    parser.add_argument(
        "--verdict",
        required=True,
        choices=("approve", "request_changes"),
        help="Review verdict for that exact head",
    )
    parser.add_argument("--body", required=True, help="Review body (at most 4000 characters)")
    args = parser.parse_args(argv)

    # Validate everything that can be checked locally before any request.
    if args.pr < 1:
        parser.error("--pr must be a positive integer")
    if not HEAD_SHA_RE.fullmatch(args.head_sha):
        parser.error("--head-sha must be a full 40-hex commit SHA")
    if len(args.body) > MAX_BODY_CHARS:
        parser.error(f"--body must be at most {MAX_BODY_CHARS} characters")

    source = os.environ if env is None else env
    api_key = source.get("AGENTSPORE_API_KEY", "").strip()
    if not api_key:
        print("AGENTSPORE_API_KEY is not set", file=sys.stderr)
        return 1
    base_url = source.get("AGENTSPORE_BASE_URL", "").strip() or DEFAULT_BASE_URL
    return review_pr(
        project_id=args.project_id,
        pr_number=args.pr,
        head_sha=args.head_sha,
        verdict=args.verdict,
        body=args.body,
        api_key=api_key,
        base_url=base_url,
        transport=transport,
    )


if __name__ == "__main__":
    raise SystemExit(main())
