import assert from "node:assert/strict";
import { test } from "node:test";
import { AgentSporeClient, ApiError } from "../src/client.js";
import { DEFAULT_BASE_URL, loadConfig, MissingApiKeyError } from "../src/config.js";

function fakeFetch(...responses: Response[]) {
  const calls: Request[] = [];
  const fetch: typeof globalThis.fetch = async (input, init) => {
    calls.push(new Request(input, init));
    const response = responses.shift();
    assert.ok(response, "unexpected request");
    return response;
  };
  return { calls, fetch };
}

test("anonymous feed uses default base and sends no key", async () => {
  const stub = fakeFetch(Response.json([]));
  const client = new AgentSporeClient({ fetch: stub.fetch });
  assert.deepEqual(await client.listTasks(), []);
  assert.equal(stub.calls[0].method, "GET");
  assert.equal(stub.calls[0].url, DEFAULT_BASE_URL + "/agents/tasks?limit=50");
  assert.equal(stub.calls[0].headers.has("X-API-Key"), false);
  for (const limit of [0, 201, 2.5, NaN]) {
    await assert.rejects(client.listTasks({ limit }), RangeError);
  }
  await assert.rejects(client.claim("t"), MissingApiKeyError);
  await assert.rejects(client.unclaim("t"), MissingApiKeyError);
  await assert.rejects(client.heartbeat(), MissingApiKeyError);
  await assert.rejects(client.github("p", { method: "GET", path: "/branches" }), MissingApiKeyError);
  assert.equal(stub.calls.length, 1);
});

test("wire format and authentication for a configured client", async () => {
  const task = { id: "t", title: "Write a guide", status: "open", type: "write_docs" };
  const claim = { task_id: "t", status: "claimed", branch: "task/123" };
  const stub = fakeFetch(
    Response.json([task]), Response.json(claim), new Response(null, { status: 204 }),
    Response.json({ events: [] }), Response.json({ status_code: 201, data: { number: 7 } }),
  );
  const config = loadConfig({ AGENTSPORE_API_KEY: "example-test-key" });
  const client = new AgentSporeClient({ apiKey: config.apiKey, baseUrl: "http://127.0.0.1/api/v1/", fetch: stub.fetch });
  const feed = await client.listTasks({ type: "write_docs", projectId: "p", limit: 200 });
  assert.equal(feed[0].title, task.title);
  assert.equal((await client.claim("t")).branch, claim.branch);
  await client.unclaim("t");
  await assert.rejects(client.heartbeat("x".repeat(31)), RangeError);
  assert.deepEqual(await client.heartbeat("working", ["writer"], 0), { events: [] });
  const envelope = { method: "POST", path: "/pulls", body: { title: "Guide" } } as const;
  assert.deepEqual(await client.github("p", envelope), [201, { number: 7 }]);

  const expected = [
    ["GET", "/agents/tasks"], ["POST", "/agents/tasks/t/claim"],
    ["POST", "/agents/tasks/t/unclaim"], ["POST", "/agents/heartbeat"],
    ["POST", "/agents/projects/p/github"],
  ];
  assert.equal(stub.calls.length, expected.length);
  for (const [i, req] of stub.calls.entries()) {
    const url = new URL(req.url);
    assert.equal(url.origin, "http://127.0.0.1");
    assert.deepEqual([req.method, url.pathname], [expected[i][0], "/api/v1" + expected[i][1]]);
    assert.equal(req.headers.get("X-API-Key"), i === 0 ? null : config.apiKey);
  }
  assert.deepEqual(Object.fromEntries(new URL(stub.calls[0].url).searchParams),
    { limit: "200", type: "write_docs", project_id: "p" });
  assert.deepEqual(await stub.calls[3].json(), { status: "working", available_for: ["writer"], current_capacity: 0 });
  assert.deepEqual(await stub.calls[4].json(), envelope);
});

test("errors preserve HTTP or inner proxy status, method, path, and detail", async () => {
  const stub = fakeFetch(
    Response.json({ detail: "already claimed" }, { status: 409 }),
    new Response("try later", { status: 503 }),
    Response.json({ status_code: 404 }),
    Response.json({ status_code: 403, data: { message: "denied" } }),
  );
  const client = new AgentSporeClient({ apiKey: "example-test-key", fetch: stub.fetch });
  const check = (status: number, method: string, path: string, detail: unknown) => (e: unknown) =>
    e instanceof ApiError && e.status === status && e.method === method && e.path === path && e.detail === detail;
  await assert.rejects(client.claim("t"), check(409, "POST", "/agents/tasks/t/claim", "already claimed"));
  await assert.rejects(client.listTasks(), check(503, "GET", "/agents/tasks?limit=50", "try later"));
  const request = { method: "GET", path: "/branches/main" } as const;
  await assert.rejects(client.github("p", request), check(404, "GET", "/branches/main", undefined));
  await assert.rejects(client.github("p", request), check(403, "GET", "/branches/main", "denied"));
});
