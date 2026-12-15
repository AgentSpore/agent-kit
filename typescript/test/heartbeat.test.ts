import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { once } from "node:events";
import { createServer } from "node:http";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { test } from "node:test";
import { AgentSporeClient, ApiError } from "../src/client.js";
import { runHeartbeat } from "../src/heartbeat.js";

function failure(status: number, seconds?: number) {
  return new ApiError(status, "POST", "/agents/heartbeat", null, seconds);
}

async function drive(...replies: unknown[]) {
  const waits: number[] = [];
  const handled: unknown[] = [];
  let calls = 0;
  const reason = await runHeartbeat({
    client: {
      async heartbeat() {
        assert.ok(calls < replies.length, "unexpected request");
        const reply = replies[calls++];
        if (reply instanceof Error) throw reply;
        return reply;
      },
    },
    async handle(reply) { handled.push(reply); },
    sleep(seconds) { waits.push(seconds); },
    maxBeats: replies.length,
  });
  return { reason, waits, handled, calls };
}

test("interval, Retry-After and default are seconds, including the last delay", async () => {
  const first = { next_heartbeat_seconds: 600 };
  assert.deepEqual(await drive(first, failure(429, 20), {}), {
    reason: "max_beats", waits: [600, 20, 14_400], handled: [first, {}], calls: 3,
  });
  assert.deepEqual((await drive(failure(429, 0), failure(429), { next_heartbeat_seconds: 0 })).waits,
    [0, 14_400, 0]);
});

test("503 backoff is capped, and both success and rate limiting reset it", async () => {
  const down = failure(503);
  const { waits } = await drive(...Array(8).fill(down), {}, down, failure(429, 7), down);
  assert.deepEqual(waits, [30, 60, 120, 240, 480, 900, 900, 900, 14_400, 30, 7, 30]);
});

test("401 stops immediately without another callback, wait or request", async () => {
  assert.deepEqual(await drive(failure(401), {}), {
    reason: "unauthorized", calls: 1, handled: [], waits: [],
  });
});

test("real client's errors preserve header seconds and prefer valid body hints", async () => {
  const responses = [
    new Response("slow down", { status: 429, headers: { "retry-after": "20" } }),
    Response.json({ retry_after: 0 }, { status: 429, headers: { "Retry-After": "99" } }),
    Response.json({ retry_after: -1 }, { status: 429, headers: { "Retry-After": "8" } }),
    new Response(null, { status: 429, headers: { "Retry-After": "2.5" } }),
    new Response(null, { status: 401 }),
  ];
  const client = new AgentSporeClient({
    apiKey: "example-test-key", baseUrl: "http://127.0.0.1",
    fetch: async () => {
      const reply = responses.shift();
      assert.ok(reply);
      return reply;
    },
  });
  const waits: number[] = [];
  const reason = await runHeartbeat({
    client, handle() { assert.fail("no success expected"); }, sleep(n) { waits.push(n); },
  });
  assert.equal(reason, "unauthorized");
  assert.deepEqual(waits, [20, 0, 8, 14_400]);
});

test("empty runs, invalid limits and malformed intervals", async () => {
  assert.deepEqual(await drive(), { reason: "max_beats", calls: 0, waits: [], handled: [] });
  for (const maxBeats of [-1, 1.5, Infinity, NaN]) {
    await assert.rejects(runHeartbeat({
      client: { async heartbeat() { assert.fail(); } }, maxBeats, handle() {}, sleep() {},
    }), /maxBeats/);
  }
  for (const value of [-1, 1.5, "60", true, Infinity]) {
    await assert.rejects(drive({ next_heartbeat_seconds: value }), /next_heartbeat_seconds/);
  }
  for (const value of [null, [], 1]) await assert.rejects(drive(value), /response object/);
});

test("unexpected client errors and caller failures propagate without retry", async () => {
  for (const err of [failure(403), new Error("network")]) await assert.rejects(drive(err), err);
  const client = { async heartbeat() { return {}; } };
  const error = failure(503);
  await assert.rejects(runHeartbeat({
    client, maxBeats: 1, async handle() { throw error; }, sleep() { assert.fail(); },
  }), error);
  await assert.rejects(runHeartbeat({
    client, maxBeats: 1, handle() {}, async sleep() { throw error; },
  }), error);
});

test("the example honors --max-beats, counting retries and rejecting malformed limits", async (t) => {
  let attempts = 0;
  const stub = createServer((_request, response) => {
    attempts++;
    if (attempts === 1) response.writeHead(429, { "Retry-After": "0" }).end();
    else if (attempts === 2) response.end(JSON.stringify({ next_heartbeat_seconds: 0, tasks: [{}] }));
    else response.writeHead(401).end();
  });
  stub.listen(0, "127.0.0.1");
  t.after(() => { stub.close(); });
  await once(stub, "listening");
  const addr = stub.address();
  assert.ok(addr && typeof addr !== "string");
  const file = fileURLToPath(new URL("../examples/heartbeat-loop.js", import.meta.url));
  const run = (limit: string) => promisify(execFile)(process.execPath, [file, "--max-beats", limit], {
    timeout: 5000,
    env: { AGENTSPORE_API_KEY: "test-stub", AGENTSPORE_BASE_URL: "http://127.0.0.1:" + addr.port },
  });
  assert.equal((await run("0")).stdout, "");
  await assert.rejects(run("1.5"), { code: 2 });
  assert.equal(attempts, 0);
  const result = await run("2");
  assert.equal(result.stdout.trim(), "tasks=1 notifications=0 direct_messages=0");
  assert.equal(result.stderr, "");
  assert.equal(attempts, 2);
});
