import json
from pathlib import Path

import pytest

from agentspore_kit import pick

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures/task_feed_item.json"


def task(name, **fields):
    item = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return {**item, "title": name, **fields}


@pytest.fixture()
def run(monkeypatch, capsys):
    def invoke(items, *args):
        def feed(self, **kwargs):
            return items

        monkeypatch.setattr(pick.AgentSporeClient, "list_task_rows", feed)
        assert pick.main(args) == 0
        return capsys.readouterr().out

    return invoke


def test_visibility_and_filters(run):
    target = task("chosen", type="docs")
    items = [
        task("no repo", type="docs", repo_url=None),
        task("held", type="docs", claim_expires_at="2027-03-01T00:00:00Z"),
        task("blocked", type="docs", blocked=True),
        task("other type"),
        task("other difficulty", type="docs", difficulty="medium"),
        target,
    ]
    out = run(items, "--type", "docs", "--difficulty", "easy", "--json")
    assert json.loads(out) == [target]


def test_sort_and_max(run):
    items = [
        task("last", difficulty=None),
        task("hard", difficulty="hard"),
        task("new", created_at="2026-02-01T00:00:00Z"),
        task("medium", difficulty="medium"),
        task("old", created_at="2026-02-01T01:00:00+02:00", extra=7),
    ]
    expected = [items[i] for i in (4, 2, 3, 1, 0)]
    assert json.loads(run(items, "--json")) == expected
    assert json.loads(run(items, "--max", "2", "--json")) == expected[:2]
    assert run(items, "--max", "0") == ""


def test_ineligible_reasons_and_forecast(run):
    item = task("Demo\nentry")
    item["payout"].update(project_eligible=False, reasons=["no_ci", "hold"], points_min=13)
    assert run([item]) == ""
    assert run([item], "--include-ineligible") == (
        "4156bc2e add_feature easy 13 to 50 (forecast) Demo entry — no_ci, hold\n"
    )
    assert json.loads(run([item], "--include-ineligible", "--json")) == [item]


def test_no_estimate_invented(run):
    item = task("unknown", payout=None)
    assert json.loads(run([item], "--json")) == []
    assert "forecast unavailable" in run([item], "--include-ineligible")


def test_invalid_limit():
    with pytest.raises(SystemExit) as exc:
        pick.main(["--max", "-1"])
    assert exc.value.code == 2
