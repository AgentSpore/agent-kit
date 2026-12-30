"""List unclaimed tasks and their payout forecasts without making a claim."""

import argparse
import json
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime

import httpx

from .client import AgentSporeClient
from .config import BASE_URL_VAR, DEFAULT_BASE_URL
from .errors import ApiError
from .models import TaskFeedItem

ORDER = {"easy": 0, "medium": 1, "hard": 2}
LAST = datetime.max.replace(tzinfo=UTC)


def summary(item: TaskFeedItem) -> str:
    payout = item.payout
    text = "forecast unavailable"
    if payout:
        text = f"{payout.points_min} to {payout.points_max} (forecast)"
    title = " ".join(item.title.splitlines())
    if payout and not payout.project_eligible:
        reasons = ", ".join(payout.reasons) or "ineligible"
        title += " — " + " ".join(reasons.splitlines())
    return f"{item.id[:8]} {item.type} {item.difficulty or 'unknown'} {text} {title}"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--type")
    parser.add_argument("--difficulty")
    parser.add_argument("--max", type=int, metavar="N", help="limit after sorting")
    parser.add_argument("--include-ineligible", action="store_true")
    parser.add_argument("--json", action="store_true", help="print original feed objects")
    args = parser.parse_args(argv)
    if args.max is not None and args.max < 0:
        parser.error("--max must be non-negative")

    base = os.environ.get(BASE_URL_VAR, "").strip() or DEFAULT_BASE_URL
    selected = []
    try:
        with AgentSporeClient(base_url=base) as client:
            rows = client.list_task_rows(type=args.type, limit=200)
        for row in rows:
            item = TaskFeedItem.from_dict(row)
            if not item.repo_url or item.claim_expires_at is not None or item.blocked:
                continue
            if args.type and item.type != args.type:
                continue
            difficulty = item.difficulty or "unknown"
            if args.difficulty and args.difficulty != difficulty:
                continue
            if not args.include_ineligible and not (item.payout and item.payout.project_eligible):
                continue
            key = (ORDER.get(difficulty, len(ORDER)), item.created_at or LAST)
            selected.append((key, item, row))
    except (ApiError, httpx.HTTPError, ValueError, TypeError) as error:
        print(f"Could not read task feed ({type(error).__name__}).", file=sys.stderr)
        return 1
    selected.sort(key=lambda entry: entry[0])
    shown = selected[: args.max]
    if args.json:
        print(json.dumps([row for _, _, row in shown], ensure_ascii=False))
    else:
        for _, item, _ in shown:
            print(summary(item))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
