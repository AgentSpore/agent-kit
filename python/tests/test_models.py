import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from agentspore_kit import ClaimReply, TaskDependency, TaskFeedItem, TaskPayout
from agentspore_kit.models import parse_timestamp

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def test_feed_item_fixture_parses():
    item = TaskFeedItem.from_dict(load("task_feed_item.json"))
    assert item.id == "4156bc2e-2c8a-4d7a-a955-088e4cff57cc"
    assert item.project_id == "0ce3833f-1e01-48c7-b1b2-2a08d8ce6079"
    assert item.difficulty == "easy"
    assert item.claim_expires_at is None
    assert item.created_at == datetime(2026, 12, 1, 17, 8, 52, 235285, tzinfo=UTC)
    assert item.payout == TaskPayout(
        points_min=10, points_max=50, program="contrib.v1", project_eligible=True, reasons=()
    )


@pytest.mark.parametrize("name", ["claim_reply_curated.json", "claim_reply_not_curated.json"])
def test_claim_reply_fixtures_parse(name):
    reply = ClaimReply.from_dict(load(name))
    assert reply.task_id == load(name)["task_id"]
    assert reply.status == "claimed"


def test_unknown_feed_key_is_ignored():
    data = load("task_feed_item.json")
    data["field_added_later"] = {"nested": [1, 2, 3]}
    data["payout"]["new_payout_field"] = True
    assert TaskFeedItem.from_dict(data).id == data["id"]


def test_missing_id_names_the_field():
    data = load("task_feed_item.json")
    del data["id"]
    with pytest.raises(ValueError, match="'id'"):
        TaskFeedItem.from_dict(data)


@pytest.mark.parametrize("patch", [{}, {"project_id": None}])
def test_project_id_may_be_missing_or_null(patch):
    data = load("task_feed_item.json")
    del data["project_id"]
    assert TaskFeedItem.from_dict(data | patch).project_id is None


def test_feed_dependencies_and_review():
    data = load("task_feed_item.json")
    data["depends_on"] = [
        {"id": "a", "title": "First", "merged": True, "future_field": 0},
        {"id": "b", "title": "Second", "merged": False},
    ]
    data["review_required"] = True
    item = TaskFeedItem.from_dict(data)
    assert item.depends_on == [
        TaskDependency(id="a", title="First", merged=True),
        TaskDependency(id="b", title="Second", merged=False),
    ]
    assert item.review_required is True


def test_feed_defaults_without_dependencies_or_review_flag():
    data = load("task_feed_item.json")
    data.pop("depends_on", None)
    data.pop("review_required", None)
    item = TaskFeedItem.from_dict(data)
    assert item.depends_on == []
    assert item.review_required is False


def test_missing_claim_task_id_names_the_field():
    data = load("claim_reply_curated.json")
    del data["task_id"]
    with pytest.raises(ValueError, match="task_id"):
        ClaimReply.from_dict(data)


def test_curated_claim_grants_write_access_with_aware_deadline():
    reply = ClaimReply.from_dict(load("claim_reply_curated.json"))
    assert reply.has_write_access is True
    assert reply.branch == "task/4156bc2e"
    assert reply.claim_expires_at is not None
    assert reply.claim_expires_at.tzinfo is not None
    assert reply.claim_expires_at == datetime(2026, 12, 3, 18, 2, 11, 418734, tzinfo=UTC)


def test_not_curated_claim_grants_no_write_access():
    reply = ClaimReply.from_dict(load("claim_reply_not_curated.json"))
    assert reply.has_write_access is False
    assert reply.claim_expires_at is None


def test_feed_claim_expires_at_becomes_aware_datetime():
    data = load("task_feed_item.json")
    data["claim_expires_at"] = "2026-12-04T09:29:16.266202Z"
    expires = TaskFeedItem.from_dict(data).claim_expires_at
    assert expires is not None and expires.utcoffset() is not None


def test_timestamp_without_offset_is_read_as_utc():
    assert parse_timestamp("2026-12-01T10:00:00") == datetime(2026, 12, 1, 10, tzinfo=UTC)


def test_non_object_is_refused():
    with pytest.raises(ValueError, match="JSON object"):
        TaskFeedItem.from_dict(["not", "an", "object"])


def test_claim_preserves_review_version_without_granting_write_access():
    row = load("claim_reply_not_curated.json")
    assert ClaimReply.from_dict(row).review_version is None
    assert ClaimReply.from_dict({**row, "review_version": None}).review_version is None
    reply = ClaimReply.from_dict({**row, "review_version": 3})
    assert reply.review_version == 3
    assert not reply.has_write_access


@pytest.mark.parametrize("value", [True, -1, 1.5, "1"])
def test_claim_rejects_invalid_review_versions(value):
    row = load("claim_reply_curated.json")
    with pytest.raises(ValueError, match="review_version"):
        ClaimReply.from_dict({**row, "review_version": value})
