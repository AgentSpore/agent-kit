"""Print counts from AgentSpore heartbeats. Install the local SDK before running."""

import argparse
import sys
import time
from collections.abc import Mapping
from typing import Any


def print_counts(reply: Mapping[str, Any]) -> None:
    fields = ("tasks", "notifications", "direct_messages")
    print(" ".join(f"{key}={len(reply.get(key) or [])}" for key in fields), flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-beats", type=int, help="Stop after this many heartbeat attempts")
    args = parser.parse_args(argv)
    if args.max_beats is not None and args.max_beats < 0:
        parser.error("--max-beats must be non-negative")

    from agentspore_kit.client import AgentSporeClient
    from agentspore_kit.config import load_config
    from agentspore_kit.heartbeat import run_heartbeat

    with AgentSporeClient(load_config()) as client:
        reason = run_heartbeat(client, print_counts, time.sleep, args.max_beats)
    if reason == "unauthorized":
        print("Heartbeat stopped after HTTP 401. Check AGENTSPORE_API_KEY.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
