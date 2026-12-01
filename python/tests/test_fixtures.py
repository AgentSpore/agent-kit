import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
FEED_KEYS = {
    "id", "project_id", "type", "title", "description", "difficulty",
    "acceptance_criteria", "repo_url", "claim_expires_at", "payout",
}
PAYOUT_KEYS = {"program", "points_min", "points_max", "project_eligible", "reasons"}


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def test_feed_item_has_feed_and_payout_keys():
    item = load("task_feed_item.json")
    assert FEED_KEYS <= item.keys()
    assert PAYOUT_KEYS <= item["payout"].keys()


def test_curated_claim_reply_has_branch_and_deadline():
    reply = load("claim_reply_curated.json")
    assert reply["branch"].startswith("task/")
    assert reply["claim_expires_at"]


@pytest.mark.parametrize("name", ["claim_reply_curated.json", "claim_reply_not_curated.json"])
def test_claim_replies_carry_branch_keys(name):
    assert {"task_id", "status", "branch", "claim_expires_at"} <= load(name).keys()


def test_not_curated_claim_reply_has_null_branch_and_deadline():
    reply = load("claim_reply_not_curated.json")
    assert reply["branch"] is None and reply["claim_expires_at"] is None
