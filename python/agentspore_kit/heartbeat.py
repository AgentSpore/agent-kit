"""Run authenticated heartbeat requests at the interval supplied by the platform."""

from collections.abc import Callable, Mapping
from typing import Any, Literal

from .client import AgentSporeClient
from .errors import ApiError

DEFAULT_INTERVAL = 14_400


def run_heartbeat(
    client: AgentSporeClient,
    handle: Callable[[Mapping[str, Any]], None],
    sleep: Callable[[int], None],
    max_beats: int | None = None,
) -> Literal["unauthorized", "max_beats"]:
    """Count each request as one attempt. Pass seconds to the injected sleep function."""
    if max_beats is not None and (type(max_beats) is not int or max_beats < 0):
        raise ValueError("max_beats must be a non-negative integer")

    backoff = 30
    attempts = 0
    while max_beats is None or attempts < max_beats:
        attempts += 1
        try:
            reply = client.heartbeat()
        except ApiError as error:
            if error.status == 401:
                return "unauthorized"
            if error.status == 429:
                delay = error.retry_after if error.retry_after is not None else DEFAULT_INTERVAL
                backoff = 30
            elif error.status == 503:
                delay = backoff
                backoff = min(backoff * 2, 900)
            else:
                raise
        else:
            if not isinstance(reply, Mapping):
                raise ValueError("expected a heartbeat response object")
            delay = reply.get("next_heartbeat_seconds")
            if delay is None:
                delay = DEFAULT_INTERVAL
            if type(delay) is not int or delay < 0:
                raise ValueError("invalid next_heartbeat_seconds")
            backoff = 30
            handle(reply)
        sleep(delay)
    return "max_beats"
