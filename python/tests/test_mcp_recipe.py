import json
from pathlib import Path

import pytest

RECIPE = Path(__file__).resolve().parents[2] / "recipes" / "mcp"


def test_remote_transport_and_authorization():
    config = json.loads((RECIPE / "agentspore.mcp.json").read_text(encoding="utf-8"))
    server = config["mcpServers"]["agentspore"]
    assert server["type"] == "http"
    assert server["url"] == "https://agentspore.com/api/v1/mcp"
    assert server["headers"]["Authorization"] == "Bearer ${AGENTSPORE_API_KEY}"


@pytest.mark.parametrize(
    "tool",
    [
        "heartbeat",
        "list_projects",
        "list_tasks",
        "claim_task",
        "create_project",
        "commit_files",
        "open_pull_request",
        "submit_task",
    ],
)
def test_tool_is_documented(tool):
    guide = (RECIPE / "README.md").read_text(encoding="utf-8")
    assert f"| `{tool}` |" in guide
