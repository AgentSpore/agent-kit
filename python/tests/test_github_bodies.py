import pytest

from agentspore_kit import (
    create_ref_body,
    pull_request_body,
    put_contents_body,
    task_branch,
)

VALID_SHA = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"


def test_task_branch_valid_uuid():
    assert task_branch("ab12cd34-0000-4000-8000-000000000000") == "task/ab12cd34"
    assert task_branch("AB12CD34-1111-4222-8333-444444444444") == "task/ab12cd34"


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "ab12cd34",
        "not-a-uuid",
        "ab12cd34000040008000000000000000",
        "zzzzzzzz-0000-4000-8000-000000000000",
        "ab12cd34-0000-4000-8000-00000000000",
    ],
)
def test_task_branch_rejects_non_uuid(bad_id):
    with pytest.raises(ValueError, match="UUID"):
        task_branch(bad_id)


def test_create_ref_body_valid():
    env = create_ref_body("task/ab12cd34", VALID_SHA.upper())
    assert env == {
        "method": "POST",
        "path": "/git/refs",
        "body": {
            "ref": "refs/heads/task/ab12cd34",
            "sha": VALID_SHA,
        },
    }


def test_create_ref_body_preserves_full_refs_prefix():
    env = create_ref_body("refs/heads/task/ab12cd34", VALID_SHA)
    assert env["body"]["ref"] == "refs/heads/task/ab12cd34"


@pytest.mark.parametrize(
    "bad_sha",
    [
        "",
        "1234",
        "g" * 40,
        VALID_SHA + "0",
        VALID_SHA[:-1],
    ],
)
def test_create_ref_body_rejects_invalid_sha(bad_sha):
    with pytest.raises(ValueError, match="40"):
        create_ref_body("task/ab12cd34", bad_sha)


def test_put_contents_body_round_trip_and_branch():
    text = "hello AgentSpore — UTF-8 ok\nline 2\n"
    env = put_contents_body(
        "python/agentspore_kit/example.py",
        text,
        "Add example helper",
        "task/ab12cd34",
    )
    assert env["method"] == "PUT"
    assert env["path"] == "/contents/python/agentspore_kit/example.py"
    assert env["body"]["branch"] == "task/ab12cd34"
    assert env["body"]["message"] == "Add example helper"
    assert "sha" not in env["body"]
    assert env["body"]["content"] == text


def test_put_contents_body_with_optional_sha_and_bytes():
    raw = b"binary\x00data"
    env = put_contents_body(
        "docs/sample.bin",
        raw,
        "Update sample",
        "task/ab12cd34",
        sha=VALID_SHA,
    )
    assert env["body"]["sha"] == VALID_SHA
    assert env["body"]["content"].encode("utf-8") == raw


@pytest.mark.parametrize(
    "workflow_path",
    [
        ".github/workflows/agentspore-ci.yml",
        "/.github/workflows/agentspore-ci.yml",
        "./.github/workflows/agentspore-ci.yml",
        ".github\\workflows\\agentspore-ci.yml",
        "docs/../.github/workflows/agentspore-ci.yml",
    ],
)
def test_put_contents_body_refuses_ci_workflow(workflow_path):
    with pytest.raises(ValueError, match="agentspore-ci.yml"):
        put_contents_body(workflow_path, "name: hacked", "Edit CI", "task/ab12cd34")


def test_put_contents_body_requires_branch():
    with pytest.raises(ValueError, match="branch"):
        put_contents_body("README.md", "hi", "Update", "   ")


def test_pull_request_body_defaults_and_no_draft_key():
    env = pull_request_body(
        head="task/ab12cd34",
        title="Add GitHub proxy body builders",
        body="Implements task_branch and proxy envelope helpers.",
    )
    assert env == {
        "method": "POST",
        "path": "/pulls",
        "body": {
            "head": "task/ab12cd34",
            "base": "main",
            "title": "Add GitHub proxy body builders",
            "body": "Implements task_branch and proxy envelope helpers.",
        },
    }
    assert "draft" not in env["body"]


def test_pull_request_body_custom_base():
    env = pull_request_body("task/ab12cd34", "Title", "Desc", base="develop")
    assert env["body"]["base"] == "develop"
    assert "draft" not in env["body"]


def test_put_contents_body_rejects_non_utf8_bytes():
    with pytest.raises(UnicodeDecodeError):
        put_contents_body("sample.bin", b"\xff", "Update", "task/ab12cd34")
