import assert from "node:assert/strict";
import { test } from "node:test";
import { inspect } from "node:util";

import { DEFAULT_BASE_URL, MissingApiKeyError, loadConfig } from "../src/config.js";

const KEY = "test-key-value";

test("key present is returned", () => {
  assert.equal(loadConfig({ AGENTSPORE_API_KEY: KEY }).apiKey, KEY);
});

test("missing key names the variable only", () => {
  assert.throws(
    () => loadConfig({ AGENTSPORE_BASE_URL: "http://127.0.0.1:9" }),
    (error: unknown) => error instanceof MissingApiKeyError && error.message.includes("AGENTSPORE_API_KEY"),
  );
});

test("default base URL", () => {
  assert.equal(loadConfig({ AGENTSPORE_API_KEY: KEY }).baseUrl, DEFAULT_BASE_URL);
});

test("base URL override drops trailing slash", () => {
  const config = loadConfig({ AGENTSPORE_API_KEY: KEY, AGENTSPORE_BASE_URL: "http://127.0.0.1:9/api/v1/" });
  assert.equal(config.baseUrl, "http://127.0.0.1:9/api/v1");
});

test("key is hidden from JSON, inspect and spread", () => {
  const config = loadConfig({ AGENTSPORE_API_KEY: KEY });
  assert.ok(!JSON.stringify(config).includes(KEY));
  assert.ok(!inspect(config).includes(KEY));
  assert.ok(!inspect(config, { showHidden: true }).includes(KEY));
  assert.ok(!JSON.stringify({ ...config }).includes(KEY));
  assert.equal(config.apiKey, KEY);
});
