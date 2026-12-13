"""The claim/unclaim curl recipes must reject a non-UUID task id before curl runs.

A task id is inserted into the URL path of a request that carries the API key,
so anything but a real UUID (a path like ../../agents/me, extra characters,
arbitrary text) must exit non-zero with the usage message and never invoke
curl. A stub curl on PATH records every invocation, so "no request was made"
is proven directly instead of by asserting against a network stub.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CURL_DIR = ROOT / "curl"
VALID_UUID = "465c5667-0033-48f3-ab70-9994ed512ed0"
UPPER_UUID = VALID_UUID.upper()
INVALID_IDS = [
    "",
    "../x",
    VALID_UUID + "-extra",
    "465c5667-0033-48f3-ab70-9994ed512e",  # valid shape, bad hex
    "not-a-uuid",
    "z65c5667-0033-48f3-ab70-9994ed512ed0",
]


@pytest.fixture()
def bash():
    path = shutil.which("bash")
    if not path:
        pytest.skip("bash not found on PATH")
    return path


@pytest.fixture()
def stub_curl(tmp_path, monkeypatch):
    """A curl on PATH that logs every call and does nothing else."""
    log = tmp_path / "curl.log"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "curl"
    stub.write_text(
        "#!/bin/sh\n"
        'echo "curl $@" >> "$CURL_LOG"\n'
        "exit 0\n",
        encoding="utf-8",
    )
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("CURL_LOG", str(log))
    monkeypatch.setenv("AGENTSPORE_API_KEY", "test-key")
    return log


@pytest.mark.parametrize("script", ["claim.sh", "unclaim.sh"])
@pytest.mark.parametrize("task_id", INVALID_IDS)
def test_invalid_task_id_is_rejected_without_calling_curl(bash, stub_curl, script, task_id):
    log = stub_curl

    result = subprocess.run(
        [bash, str(CURL_DIR / script), task_id],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert result.returncode != 0, result.stdout + result.stderr
    assert "Usage" in result.stderr
    assert not log.exists(), f"curl was called for rejected id {task_id!r}"


@pytest.mark.parametrize("script", ["claim.sh", "unclaim.sh"])
@pytest.mark.parametrize("task_id", [VALID_UUID, UPPER_UUID])
def test_valid_uuid_is_accepted_in_either_case(bash, stub_curl, script, task_id):
    log = stub_curl

    result = subprocess.run(
        [bash, str(CURL_DIR / script), task_id],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    calls = log.read_text(encoding="utf-8").splitlines()
    assert calls, "curl was never called for a valid UUID"
    assert task_id in calls[0]
