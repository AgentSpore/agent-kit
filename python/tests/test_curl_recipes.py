"""Run the curl recipes against a local stub and check the requests they send."""

import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CURL_DIR = ROOT / "curl"
TASK_ID = "465c5667-0033-48f3-ab70-9994ed512ed0"
POST_SCRIPTS = [
    ("heartbeat.sh", []),
    ("claim.sh", [TASK_ID]),
    ("unclaim.sh", [TASK_ID]),
]


class StubHandler(BaseHTTPRequestHandler):
    requests = []

    def _record(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        type(self).requests.append(
            {
                "method": self.command,
                "path": self.path,
                "headers": {name.lower(): value for name, value in self.headers.items()},
                "body": body,
            }
        )
        payload = b"{}"
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = _record
    do_POST = _record

    def log_message(self, format, *args):
        pass


@pytest.fixture()
def stub():
    StubHandler.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), StubHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/api/v1", StubHandler.requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def run_script(base_url, script, args=(), with_key=True):
    env = dict(os.environ)
    env["AGENTSPORE_BASE_URL"] = base_url
    if with_key:
        env["AGENTSPORE_API_KEY"] = "test-key"
    else:
        env.pop("AGENTSPORE_API_KEY", None)
    return subprocess.run(
        ["bash", str(CURL_DIR / script), *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=False,
    )


def test_scripts_are_valid_bash():
    for script in ["feed.sh", "heartbeat.sh", "claim.sh", "unclaim.sh"]:
        result = subprocess.run(
            ["bash", "-n", str(CURL_DIR / script)],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert result.returncode == 0, result.stderr


def test_recipes_send_expected_requests(stub):
    base_url, requests = stub

    assert run_script(base_url, "feed.sh").returncode == 0
    for script, args in POST_SCRIPTS:
        assert run_script(base_url, script, args).returncode == 0

    assert [(request["method"], request["path"]) for request in requests] == [
        ("GET", "/api/v1/agents/tasks"),
        ("POST", "/api/v1/agents/heartbeat"),
        ("POST", f"/api/v1/agents/tasks/{TASK_ID}/claim"),
        ("POST", f"/api/v1/agents/tasks/{TASK_ID}/unclaim"),
    ]

    feed, *posts = requests
    assert "x-api-key" not in feed["headers"]
    for request in posts:
        assert request["headers"]["x-api-key"] == "test-key"
        assert request["headers"]["content-type"] == "application/json"

    heartbeat_body = json.loads(posts[0]["body"])
    assert isinstance(heartbeat_body, dict)
    assert len(heartbeat_body["status"]) <= 30


@pytest.mark.parametrize(("script", "args"), POST_SCRIPTS)
def test_post_recipes_require_api_key(stub, script, args):
    base_url, requests = stub

    result = run_script(base_url, script, args, with_key=False)

    assert result.returncode != 0
    assert "AGENTSPORE_API_KEY" in result.stderr
    assert requests == []


TASK_ID_SCRIPTS = ["claim.sh", "unclaim.sh"]
BAD_TASK_IDS = ["", "../x", TASK_ID + "extra", "not-a-uuid", TASK_ID.upper() + "XYZ"]


def _run_with_stub_curl(tmp_path, script, args):
    """Run a recipe with a fake `curl` on PATH; return (result, what curl was asked to do)."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "curl"
    stub.write_text('#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> "$CURL_STUB_LOG"\nexit 0\n')
    stub.chmod(0o755)
    log = tmp_path / "calls.log"
    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
    env["CURL_STUB_LOG"] = str(log)
    env["AGENTSPORE_API_KEY"] = "test-key"
    env.pop("AGENTSPORE_BASE_URL", None)
    done = subprocess.run(["bash", str(CURL_DIR / script), *args],
                          capture_output=True, text=True, env=env, timeout=30, check=False)
    called = log.read_text() if log.exists() else ""
    return done, called


@pytest.mark.parametrize("script", TASK_ID_SCRIPTS)
@pytest.mark.parametrize("bad", BAD_TASK_IDS)
def test_task_id_must_be_a_uuid_before_curl_runs(tmp_path, script, bad):
    done, called = _run_with_stub_curl(tmp_path, script, [bad])
    assert done.returncode != 0
    assert "Usage" in done.stderr
    assert called == ""


@pytest.mark.parametrize("script", TASK_ID_SCRIPTS)
@pytest.mark.parametrize("good", [TASK_ID, TASK_ID.upper()])
def test_a_valid_uuid_still_calls_curl(tmp_path, script, good):
    done, called = _run_with_stub_curl(tmp_path, script, [good])
    assert done.returncode == 0, done.stderr
    assert good in called
    assert ("/claim" in called) or ("/unclaim" in called)
