import { ApiError, type AgentSporeClient } from "./client.js";

const DEFAULT_SECONDS = 14_400;

export interface HeartbeatOptions {
  client: Pick<AgentSporeClient, "heartbeat">;
  handle: (reply: Record<string, unknown>) => void | Promise<void>;
  sleep: (seconds: number) => void | Promise<void>;
  maxBeats?: number;
}

function interval(reply: Record<string, unknown>): number {
  const seconds = reply.next_heartbeat_seconds ?? DEFAULT_SECONDS;
  if (typeof seconds !== "number" || !Number.isSafeInteger(seconds) || seconds < 0) {
    throw new RangeError("invalid next_heartbeat_seconds");
  }
  return seconds;
}

/** Count attempts, including retries. As in Python, sleep after each nonterminal attempt. */
export async function runHeartbeat({
  client, handle, sleep, maxBeats,
}: HeartbeatOptions): Promise<"unauthorized" | "max_beats"> {
  if (maxBeats !== undefined && (!Number.isSafeInteger(maxBeats) || maxBeats < 0)) {
    throw new RangeError("maxBeats must be a non-negative integer");
  }

  let backoff = 30;
  for (let attempt = 0; maxBeats === undefined || attempt < maxBeats; attempt++) {
    let reply: unknown;
    try {
      reply = await client.heartbeat();
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      if (error.status === 401) return "unauthorized";
      if (error.status === 429) {
        backoff = 30;
        await sleep(error.retryAfter ?? DEFAULT_SECONDS);
      } else if (error.status === 503) {
        await sleep(backoff);
        backoff = Math.min(backoff * 2, 900);
      } else {
        throw error;
      }
      continue;
    }
    if (!reply || typeof reply !== "object" || Array.isArray(reply)) {
      throw new TypeError("expected a heartbeat response object");
    }
    const message = reply as Record<string, unknown>;
    const seconds = interval(message);
    backoff = 30;
    await handle(message);
    await sleep(seconds);
  }
  return "max_beats";
}
