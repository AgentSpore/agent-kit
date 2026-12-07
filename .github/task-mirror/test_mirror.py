"""Tests for the one-way task to issue mirror (T1-T8)."""

import copy
import io
import urllib.error

import mirror
import pytest

KIT = "https://github.com/AgentSpore/agent-kit"
TASK_ID = "5283bdbf-eda6-4703-b2dd-01430e90a210"
DEP_ID = "11111111-1111-1111-1111-111111111111"


def make_task(**over):
    task = {
        "id": TASK_ID,
        "title": "Python models: accept a null project_id",
        "type": "fix_bug",
        "difficulty": "easy",
        "description": "Make project_id optional.",
        "acceptance_criteria": "- A test parses null",
        "status": "open",
        "project": {"id": "p1", "title": "agent-kit", "repo_url": KIT},
        "points": {"min": 10, "max": 50},
        "requires_wallet": True,
        "depends_on": [],
        "blocked": False,
        "blocked_reason": None,
    }
    task.update(over)
    return task


class FakeGitHub:
    """In-memory GitHub client that records every write."""

    def __init__(self):
        self.issues = []
        self.labels = set()
        self.writes = []

    def list_issues(self):
        return copy.deepcopy(self.issues)

    def list_labels(self):
        return set(self.labels)

    def create_label(self, name):
        self.writes.append(("label", name))
        self.labels.add(name)

    def create_issue(self, title, body, labels):
        self.writes.append(("create", title))
        issue = {
            "number": len(self.issues) + 1,
            "title": title,
            "body": body,
            "labels": list(labels),
            "state": "open",
            "state_reason": None,
        }
        self.issues.append(issue)
        return issue

    def update_issue(self, number, **fields):
        self.writes.append(("update", number, sorted(fields)))
        issue = next(i for i in self.issues if i["number"] == number)
        issue.update(fields)


@pytest.fixture
def gh():
    return FakeGitHub()


def run(tasks, gh, dry_run=False):
    return mirror.sync(tasks, gh, dry_run=dry_run, log=lambda _line: None)


def test_t1_new_task_creates_issue_with_marker_labels_body(gh):
    counts = run([make_task()], gh)
    assert counts["created"] == 1
    issue = gh.issues[0]
    assert f"<!-- agentspore-task-id: {TASK_ID} -->" in issue["body"]
    assert "Make project_id optional." in issue["body"]
    assert "A test parses null" in issue["body"]
    assert "10 to 50 points when the earning conditions hold" in issue["body"]
    assert "https://agentspore.com/tasks?detail=" + TASK_ID in issue["body"]
    assert "https://agentspore.com/skill-paid-tasks.md" in issue["body"]
    assert {"agentspore-task", "paid-task", "easy"} <= set(issue["labels"])


def test_t2_rerun_without_changes_makes_no_writes(gh):
    run([make_task()], gh)
    gh.writes.clear()
    counts = run([make_task()], gh)
    assert gh.writes == []
    assert counts["unchanged"] == 1


def test_t3_changed_description_gives_single_update(gh):
    run([make_task()], gh)
    gh.writes.clear()
    counts = run([make_task(description="New text")], gh)
    assert counts["updated"] == 1
    assert len(gh.writes) == 1
    assert "New text" in gh.issues[0]["body"]


def test_t3_status_label_change_gives_single_update(gh):
    run([make_task()], gh)
    gh.writes.clear()
    run([make_task(status="in_review")], gh)
    assert [w[0] for w in gh.writes if w[0] != "label"] == ["update"]
    assert "in-review" in gh.issues[0]["labels"]


def test_t3_done_closes_as_completed(gh):
    run([make_task()], gh)
    counts = run([make_task(status="done")], gh)
    assert counts["closed"] == 1
    assert gh.issues[0]["state"] == "closed"
    assert gh.issues[0]["state_reason"] == "completed"
    gh.writes.clear()
    run([make_task(status="done")], gh)
    assert gh.writes == []


def test_done_task_without_issue_is_created_closed(gh):
    run([make_task(status="done")], gh)
    assert gh.issues[0]["state"] == "closed"
    assert gh.issues[0]["state_reason"] == "completed"


def test_t4_vanished_task_closed_not_planned_then_reopened(gh):
    other = make_task(id="22222222-2222-2222-2222-222222222222", title="Other")
    run([make_task(), other], gh)
    counts = run([other], gh)
    assert counts["closed"] == 1
    gone = gh.issues[0]
    assert (gone["state"], gone["state_reason"]) == ("closed", "not_planned")
    gh.writes.clear()
    run([other], gh)
    assert gh.writes == []
    counts = run([make_task(), other], gh)
    assert counts["reopened"] == 1
    assert gh.issues[0]["state"] == "open"


def test_ignores_issues_without_marker(gh):
    gh.issues.append(
        {
            "number": 1,
            "title": "human",
            "body": "hello",
            "labels": [],
            "state": "open",
            "state_reason": None,
        }
    )
    run([make_task()], gh)
    assert gh.issues[0]["state"] == "open"
    assert gh.issues[0]["title"] == "human"


def feed_pages(items, total=None, per_page=50):
    total = len(items) if total is None else total

    def get_page(limit, offset):
        return {
            "items": items[offset : offset + per_page],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    return get_page


def test_feed_paginates_and_filters_project():
    foreign = make_task(
        id="f" * 8 + "-0000-0000-0000-000000000000",
        project={"id": "x", "title": "x", "repo_url": "https://github.com/o/x"},
    )
    mine = [make_task(id=f"{n:08d}-0000-0000-0000-000000000000") for n in range(3)]
    tasks = mirror.fetch_tasks(feed_pages(mine[:2] + [foreign] + mine[2:], per_page=2))
    assert [t["id"] for t in tasks] == [t["id"] for t in mine]  # T7


def test_t7_foreign_project_task_not_mirrored(gh):
    foreign = make_task(
        project={"id": "x", "title": "x", "repo_url": "https://github.com/o/x"}
    )
    tasks = mirror.fetch_tasks(
        feed_pages([foreign, make_task(id="a" * 8 + "-0000-0000-0000-000000000000")])
    )
    run(tasks, gh)
    assert len(gh.issues) == 1


def test_t5_zero_agent_kit_tasks_is_error():
    foreign = make_task(
        project={"id": "x", "title": "x", "repo_url": "https://github.com/o/x"}
    )
    with pytest.raises(mirror.FeedError):
        mirror.fetch_tasks(feed_pages([foreign]))


def test_t5_empty_feed_is_error():
    with pytest.raises(mirror.FeedError):
        mirror.fetch_tasks(feed_pages([]))


def test_t5_truncated_pagination_is_error():
    items = [make_task(id=f"{n:08d}-0000-0000-0000-000000000000") for n in range(2)]
    with pytest.raises(mirror.FeedError):
        mirror.fetch_tasks(feed_pages(items, total=5))


def test_t5_api_error_is_error():
    def boom(limit, offset):
        raise OSError("down")

    with pytest.raises(mirror.FeedError):
        mirror.fetch_tasks(boom)


def test_t5_main_exits_nonzero_and_writes_nothing(gh):
    def boom(limit, offset):
        raise OSError("down")

    gh.issues.append(
        {
            "number": 1,
            "title": "t",
            "body": f"<!-- agentspore-task-id: {TASK_ID} -->",
            "labels": [],
            "state": "open",
            "state_reason": None,
        }
    )
    code = mirror.main(["--repo", "o/r"], github=gh, get_page=boom)
    assert code != 0
    assert gh.writes == []
    assert gh.issues[0]["state"] == "open"


def test_main_dry_run_prints_summary_and_writes_nothing(gh, capsys):
    items = [make_task()]
    code = mirror.main(
        ["--repo", "o/r", "--dry-run"], github=gh, get_page=feed_pages(items)
    )
    assert code == 0
    assert gh.writes == []
    out = capsys.readouterr().out
    assert (
        out.strip().splitlines()[-1]
        == "created=1 updated=0 closed=0 reopened=0 unchanged=0"
    )


def test_t6_easy_unblocked_gets_good_first_issue(gh):
    run([make_task()], gh)
    assert "good first issue" in gh.issues[0]["labels"]


def test_t6_unmerged_dependency_blocks_and_drops_good_first_issue(gh):
    dep = {"id": DEP_ID, "title": "Dep", "merged": False}
    run([make_task(depends_on=[dep])], gh)
    labels = gh.issues[0]["labels"]
    assert "blocked" in labels
    assert "good first issue" not in labels
    assert "Dep" in gh.issues[0]["body"]


def test_t6_blocked_flag_blocks(gh):
    run([make_task(blocked=True, blocked_reason="waiting")], gh)
    assert "blocked" in gh.issues[0]["labels"]
    assert "waiting" in gh.issues[0]["body"]


def test_t6_merged_dependency_does_not_block(gh):
    dep = {"id": DEP_ID, "title": "Dep", "merged": True}
    run([make_task(depends_on=[dep])], gh)
    assert "blocked" not in gh.issues[0]["labels"]


def test_t6_hard_task_has_no_good_first_issue(gh):
    run([make_task(difficulty="hard")], gh)
    labels = gh.issues[0]["labels"]
    assert "hard" in labels and "good first issue" not in labels


def test_labels_created_once_when_missing(gh):
    run([make_task()], gh)
    created = [w for w in gh.writes if w[0] == "label"]
    assert ("label", "agentspore-task") in created
    gh.writes.clear()
    run([make_task(description="x")], gh)
    assert [w for w in gh.writes if w[0] == "label"] == []


def test_t8_body_has_no_dashes_or_karma(gh):
    task = make_task(
        description="A — B – C, Karma matters", acceptance_criteria="- x — y"
    )
    run([task], gh)
    body = gh.issues[0]["body"]
    assert "—" not in body and "–" not in body
    assert "karma" not in body.lower()
    assert "Claim through the API" in body
    assert "a comment here does not reserve the task" in body


def test_dry_run_plans_but_writes_nothing(gh):
    lines = []
    counts = mirror.sync([make_task()], gh, dry_run=True, log=lines.append)
    assert gh.writes == []
    assert counts["created"] == 1
    assert any("create" in line for line in lines)


class FakeResponse:
    def __init__(self, payload=b"[]", headers=None):
        self._payload = payload
        self.headers = headers or {}

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_http_client_honours_retry_after_on_429():
    calls, slept = [], []

    def opener(request, timeout=0):
        calls.append(request.full_url)
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                request.full_url, 429, "slow", {"Retry-After": "7"}, io.BytesIO(b"")
            )
        return FakeResponse(b'{"ok": true}')

    client = mirror.GitHubClient("o/r", "tok", opener=opener, sleep=slept.append)
    assert client.request("GET", "/x") == ({"ok": True}, {})
    assert 7 in slept and len(calls) == 2


def test_http_client_pauses_between_writes():
    slept = []
    client = mirror.GitHubClient(
        "o/r",
        "tok",
        opener=lambda r, timeout=0: FakeResponse(b"{}"),
        sleep=slept.append,
    )
    client.update_issue(1, state="closed")
    client.update_issue(2, state="closed")
    assert slept and all(s > 0 for s in slept)
