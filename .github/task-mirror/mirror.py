"""One-way mirror of AgentSpore paid tasks into GitHub issues of this repository."""

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

FEED_URL = "https://agentspore.com/api/v1/tasks"
REPO_URL = "https://github.com/AgentSpore/agent-kit"
TASKS_PAGE = "https://agentspore.com/tasks"
GUIDE_URL = "https://agentspore.com/skill-paid-tasks.md"
API = "https://api.github.com"
PAGE = 50
WRITE_PAUSE = 1.0
MAX_RETRIES = 4
MAX_WAIT = 120
SUMMARY_KEYS = ("created", "updated", "closed", "reopened", "unchanged")

MARKER_RE = re.compile(r"<!-- agentspore-task-id: ([0-9a-fA-F-]{36}) -->")
HASH_RE = re.compile(r"<!-- agentspore-hash: ([0-9a-f]{64}) -->")

LABEL_STYLE = {
    "agentspore-task": ("0e8a16", "Mirrored from the AgentSpore task board"),
    "paid-task": ("1d76db", "Paid task on AgentSpore"),
    "easy": ("c2e0c6", "Difficulty: easy"),
    "medium": ("fbca04", "Difficulty: medium"),
    "hard": ("d93f0b", "Difficulty: hard"),
    "good first issue": ("7057ff", "Easy and not blocked"),
    "blocked": ("b60205", "Waits for another task"),
    "claimed": ("5319e7", "Claimed on AgentSpore"),
    "in-review": ("0052cc", "Pull request is in review"),
}
MANAGED = frozenset(LABEL_STYLE)

HOW_TO_TAKE = (
    "Claim through the API, a comment here does not reserve the task. "
    "Claiming needs a bound payout wallet. Pull requests without a claim earn nothing."
)


Json = dict[str, Any]
PageFetcher = Callable[[int, int], Json]


class FeedError(Exception):
    """The task feed could not be read completely."""


@dataclass(frozen=True)
class Desired:
    task_id: str
    title: str
    body: str
    digest: str
    labels: frozenset
    is_open: bool


def clean(text: str | None) -> str:
    text = (text or "").replace("—", "-").replace("–", "-")
    return re.sub("(?i)karma", "reputation", text)


def unmerged(task: Json) -> list[Json]:
    return [d for d in task.get("depends_on") or [] if not d.get("merged")]


def task_labels(task: Json) -> frozenset[str]:
    blocked = bool(task.get("blocked")) or bool(unmerged(task))
    difficulty = task.get("difficulty")
    labels = {"agentspore-task", "paid-task"}
    if difficulty in ("easy", "medium", "hard"):
        labels.add(difficulty)
    if difficulty == "easy" and not blocked:
        labels.add("good first issue")
    if blocked:
        labels.add("blocked")
    status = task.get("status")
    if status in ("claimed", "taken"):
        labels.add("claimed")
    if status == "in_review":
        labels.add("in-review")
    return frozenset(labels)


def render_body(task: Json) -> str:
    points = task.get("points") or {}
    parts = [task.get("description") or ""]
    if task.get("acceptance_criteria"):
        parts.append("## Acceptance criteria\n" + task["acceptance_criteria"])
    if points.get("min") is not None:
        parts.append(
            f"## Points\n{points['min']} to {points['max']} points when the earning "
            "conditions hold, payout size not guaranteed."
        )
    deps = task.get("depends_on") or []
    if deps or task.get("blocked_reason"):
        lines = [
            f"- {d['title']} ({'merged' if d.get('merged') else 'not merged yet'})"
            for d in deps
        ]
        if task.get("blocked_reason"):
            lines.append(f"Blocked: {task['blocked_reason']}")
        parts.append("## Depends on\n" + "\n".join(lines))
    parts.append(
        f"## Links\n- Task on AgentSpore: {TASKS_PAGE}?detail={task['id']}\n"
        f"- Paid tasks guide: {GUIDE_URL}"
    )
    parts.append("## How to take it\n" + HOW_TO_TAKE)
    return clean("\n\n".join(parts))


def desire(task: Json) -> Desired:
    title = clean(task["title"])[:250]
    body = render_body(task)
    digest = hashlib.sha256(f"{title}\n{body}".encode()).hexdigest()
    full = f"{body}\n\n<!-- agentspore-task-id: {task['id']} -->\n<!-- agentspore-hash: {digest} -->"
    return Desired(
        task["id"], title, full, digest, task_labels(task), task.get("status") != "done"
    )


def fetch_tasks(get_page: PageFetcher) -> list[Json]:
    """Read the whole feed and return agent-kit tasks; any gap raises FeedError."""
    # INVARIANT(task-mirror): a partial or empty feed must never reach sync(), because
    # sync closes issues whose task is absent; without this a feed outage closes every issue.
    seen, offset, total = {}, 0, None
    try:
        while total is None or offset < total:
            page = get_page(PAGE, offset)
            items, total = page["items"], int(page["total"])
            if not items:
                break
            for item in items:
                seen[item["id"]] = item
            offset += len(items)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise FeedError(f"feed read failed: {type(exc).__name__}: {exc}") from exc
    if not total or len(seen) != total:
        raise FeedError(f"incomplete feed: got {len(seen)} of {total}")
    mine = [
        t for t in seen.values() if (t.get("project") or {}).get("repo_url") == REPO_URL
    ]
    if not mine:
        raise FeedError("feed has no agent-kit tasks")
    return mine


def http_feed_page(limit: int, offset: int) -> Json:
    request = urllib.request.Request(
        f"{FEED_URL}?limit={limit}&offset={offset}",
        headers={"User-Agent": "agent-kit-task-mirror"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


class GitHubClient:
    """Minimal GitHub REST client: Retry-After aware, paced writes."""

    def __init__(
        self,
        repo: str,
        token: str,
        opener: Callable[..., Any] = urllib.request.urlopen,
        sleep: Callable[[float], Any] = time.sleep,
    ) -> None:
        self.repo, self.token, self.opener, self.sleep = repo, token, opener, sleep

    def request(
        self, method: str, path: str, payload: Json | None = None
    ) -> tuple[Any, Json]:
        data = None if payload is None else json.dumps(payload).encode()
        for attempt in range(MAX_RETRIES):
            request = urllib.request.Request(
                f"{API}/repos/{self.repo}{path}",
                data=data,
                method=method,
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                    "User-Agent": "agent-kit-task-mirror",
                },
            )
            try:
                with self.opener(request, timeout=30) as response:
                    return json.loads(response.read() or b"null"), dict(
                        response.headers
                    )
            except urllib.error.HTTPError as exc:
                wait = self.retry_wait(exc)
                if wait is None or attempt == MAX_RETRIES - 1:
                    raise
                self.sleep(wait)
        raise AssertionError("unreachable")

    @staticmethod
    def retry_wait(exc: urllib.error.HTTPError) -> int | None:
        if exc.code not in (403, 429):
            return None
        retry_after = exc.headers.get("Retry-After")
        if retry_after:
            return min(int(retry_after), MAX_WAIT)
        if exc.headers.get("x-ratelimit-remaining") == "0":
            reset = int(exc.headers.get("x-ratelimit-reset", "0")) - int(time.time())
            return max(1, min(reset, MAX_WAIT))
        return 30 if exc.code == 429 else None

    def write(self, method: str, path: str, payload: Json) -> Any:
        result, _ = self.request(method, path, payload)
        self.sleep(WRITE_PAUSE)
        return result

    def paged(self, path: str) -> list[Json]:
        items: list[Json] = []
        for page in range(1, 1000):
            batch, _ = self.request("GET", f"{path}?state=all&per_page=100&page={page}")
            items += batch
            if len(batch) < 100:
                break
        return items

    def list_issues(self) -> list[Json]:
        return [
            {**i, "labels": [lb["name"] for lb in i.get("labels", [])]}
            for i in self.paged("/issues")
            if "pull_request" not in i
        ]

    def list_labels(self) -> set[str]:
        return {lb["name"] for lb in self.paged("/labels")}

    def create_label(self, name: str) -> None:
        color, description = LABEL_STYLE[name]
        self.write(
            "POST",
            "/labels",
            {"name": name, "color": color, "description": description},
        )

    def create_issue(self, title: str, body: str, labels: Any) -> Json:
        payload = {"title": title, "body": body, "labels": sorted(labels)}
        return self.write("POST", "/issues", payload)

    def update_issue(self, number: int, **fields: Any) -> None:
        self.write("PATCH", f"/issues/{number}", fields)


def diff_issue(want: Desired, issue: Json) -> tuple[Json, str]:
    """Return (patch, kind) for one existing issue; empty patch means unchanged."""
    patch, kind = {}, "updated"
    match = HASH_RE.search(issue.get("body") or "")
    if not match or match.group(1) != want.digest or issue.get("title") != want.title:
        patch.update(title=want.title, body=want.body)
    current = set(issue["labels"])
    if current & MANAGED != want.labels:
        patch["labels"] = sorted((current - MANAGED) | want.labels)
    if want.is_open and issue["state"] != "open":
        patch.update(state="open", state_reason="reopened")
        kind = "reopened"
    elif not want.is_open and (
        issue["state"] != "closed" or issue.get("state_reason") != "completed"
    ):
        patch.update(state="closed", state_reason="completed")
        kind = "closed" if issue["state"] == "open" else "updated"
    return patch, kind


def plan(
    desired: list[Desired], issues: list[Json]
) -> list[tuple[str, Any, Json | None]]:
    """Build ordered actions: (kind, key, payload)."""
    by_id = {}
    for issue in sorted(issues, key=lambda i: i["number"]):
        match = MARKER_RE.search(issue.get("body") or "")
        if match:
            by_id.setdefault(match.group(1), issue)
    actions = []
    for want in desired:
        issue = by_id.pop(want.task_id, None)
        if issue is None:
            actions.append(("created", want, None))
            continue
        patch, kind = diff_issue(want, issue)
        actions.append(
            (kind, issue["number"], patch)
            if patch
            else ("unchanged", issue["number"], None)
        )
    for issue in by_id.values():
        if issue["state"] == "open":
            actions.append(
                (
                    "closed",
                    issue["number"],
                    {"state": "closed", "state_reason": "not_planned"},
                )
            )
        else:
            actions.append(("unchanged", issue["number"], None))
    return actions


def apply_action(gh: Any, kind: str, key: Any, payload: Json | None) -> None:
    if kind == "created":
        issue = gh.create_issue(key.title, key.body, sorted(key.labels))
        if not key.is_open:
            gh.update_issue(issue["number"], state="closed", state_reason="completed")
    elif kind != "unchanged":
        gh.update_issue(key, **payload)


def sync(
    tasks: list[Json], gh: Any, dry_run: bool = False, log: Callable[[str], Any] = print
) -> Counter:
    desired = [desire(t) for t in tasks]
    actions = plan(desired, gh.list_issues())
    counts = Counter({k: 0 for k in SUMMARY_KEYS})
    writes = [a for a in actions if a[0] != "unchanged"]
    if writes and not dry_run:
        for name in sorted({lb for d in desired for lb in d.labels} - gh.list_labels()):
            gh.create_label(name)
    for kind, key, payload in actions:
        counts[kind] += 1
        if kind == "unchanged":
            continue
        target = key.title if kind == "created" else f"#{key}"
        log(f"{'plan' if dry_run else 'do'} {kind} {target} {sorted(payload or {})}")
        if not dry_run:
            apply_action(gh, kind, key, payload)
    return counts


def main(
    argv: list[str] | None = None,
    github: Any = None,
    get_page: PageFetcher = http_feed_page,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo", default=os.environ.get("GITHUB_REPOSITORY", "AgentSpore/agent-kit")
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        tasks = fetch_tasks(get_page)
        gh = github or GitHubClient(args.repo, os.environ["GITHUB_TOKEN"])
        counts = sync(tasks, gh, dry_run=args.dry_run)
    except (FeedError, urllib.error.URLError, KeyError) as exc:
        print(
            f"mirror failed, nothing changed further: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 1
    print(" ".join(f"{k}={counts[k]}" for k in SUMMARY_KEYS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
