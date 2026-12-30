import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { test } from "node:test";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import {
  hasWriteAccess,
  parseClaimReply,
  parseTaskFeedItem,
} from "../src/types.js";

const HERE = dirname(fileURLToPath(import.meta.url));
// Compiled tests live in typescript/dist/test/, source tests in typescript/test/;
// the fixtures directory is at the repository root in both layouts.
const FIXTURES_CANDIDATES = [
  join(HERE, "..", "..", "..", "fixtures"),
  join(HERE, "..", "..", "fixtures"),
];
const FIXTURES =
  FIXTURES_CANDIDATES.find((candidate) => existsSync(join(candidate, "task_feed_item.json"))) ??
  FIXTURES_CANDIDATES[0];

function readFixture(name: string): unknown {
  return JSON.parse(readFileSync(join(FIXTURES, name), "utf8")) as unknown;
}

test("parses all three files in fixtures/", () => {
  const item = parseTaskFeedItem(readFixture("task_feed_item.json"));
  assert.equal(item.id, "4156bc2e-2c8a-4d7a-a955-088e4cff57cc");
  assert.equal(item.project_id, "0ce3833f-1e01-48c7-b1b2-2a08d8ce6079");
  assert.equal(item.payout?.points_min, 10);
  assert.equal(item.payout?.points_max, 50);
  assert.equal(item.payout?.project_eligible, true);

  const curated = parseClaimReply(readFixture("claim_reply_curated.json"));
  assert.equal(curated.branch, "task/4156bc2e");

  const notCurated = parseClaimReply(readFixture("claim_reply_not_curated.json"));
  assert.equal(notCurated.branch, null);
});

test("id set to a number throws an Error whose message contains id", () => {
  const item = readFixture("task_feed_item.json") as Record<string, unknown>;
  item["id"] = 123;
  assert.throws(
    () => parseTaskFeedItem(item),
    (error: unknown) => error instanceof Error && error.message.includes("id"),
  );
});

test("an extra unknown key parses without error", () => {
  const item = readFixture("task_feed_item.json") as Record<string, unknown>;
  item["brand_new_field"] = { nested: true };
  assert.equal(parseTaskFeedItem(item).id, "4156bc2e-2c8a-4d7a-a955-088e4cff57cc");
});

test("hasWriteAccess is true for the curated fixture and false for the other", () => {
  assert.equal(hasWriteAccess(parseClaimReply(readFixture("claim_reply_curated.json"))), true);
  assert.equal(hasWriteAccess(parseClaimReply(readFixture("claim_reply_not_curated.json"))), false);
});

test("missing required field names the field", () => {
  const item = readFixture("task_feed_item.json") as Record<string, unknown>;
  delete item["id"];
  assert.throws(
    () => parseTaskFeedItem(item),
    (error: unknown) => error instanceof Error && error.message.includes("id"),
  );
});

test("null project_id is accepted", () => {
  const item = readFixture("task_feed_item.json") as Record<string, unknown>;
  item["project_id"] = null;
  assert.equal(parseTaskFeedItem(item).project_id, null);
});

test("keeps the review version without granting branch access", () => {
  const row = readFixture("claim_reply_not_curated.json") as Record<string, unknown>;
  assert.equal(parseClaimReply(row).review_version, undefined);
  assert.equal(parseClaimReply({ ...row, review_version: null }).review_version, undefined);
  const reply = parseClaimReply({ ...row, review_version: 3 });
  assert.equal(reply.review_version, 3);
  assert.equal(hasWriteAccess(reply), false);
  for (const review_version of [true, -1, 1.5, "1"]) {
    assert.throws(() => parseClaimReply({ ...row, review_version }), /review_version/);
  }
});
