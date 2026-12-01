"""Shape smoke tests for the shared fixtures.

fixtures/task_feed_item.json is one item captured verbatim from the live
GET /agents/tasks feed on 2026-12-01. The claim replies follow the platform's
claim reply schema (task_id, status, message, branch, claim_expires_at); no live
claim was made to capture them. These tests only stop accidental edits to the
fixtures. They do not prove that the live API still has this shape.
"""

import json
from datetime import datetime
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
CLAIM_KEYS = {"task_id", "status", "message", "branch", "claim_expires_at"}


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def test_feed_item_has_a_payout_forecast():
    payout = load("task_feed_item.json")["payout"]
    assert payout["points_min"] <= payout["points_max"]
    assert isinstance(payout["reasons"], list)


def test_feed_item_created_at_keeps_the_live_format():
    created_at = load("task_feed_item.json")["created_at"]
    assert " " in created_at and created_at.endswith("+00:00")
    assert datetime.fromisoformat(created_at).tzinfo is not None


def test_curated_claim_reply_has_branch_and_deadline():
    reply = load("claim_reply_curated.json")
    assert reply["branch"] == "task/" + reply["task_id"][:8]
    assert datetime.fromisoformat(reply["claim_expires_at"]).tzinfo is not None


@pytest.mark.parametrize("name", ["claim_reply_curated.json", "claim_reply_not_curated.json"])
def test_claim_replies_carry_the_claim_keys(name):
    assert load(name).keys() == CLAIM_KEYS


def test_not_curated_claim_reply_has_null_branch_and_deadline():
    reply = load("claim_reply_not_curated.json")
    assert reply["branch"] is None and reply["claim_expires_at"] is None
