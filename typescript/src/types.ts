/**
 * Runtime types and guards for the task feed item and the claim reply.
 *
 * Mirrors python/agentspore_kit/models.py: unknown keys are ignored (the feed
 * only adds fields over time) and a bad required field throws an Error naming
 * the field. Optional fields accept a missing key or null.
 */

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function kindOf(value: unknown): string {
  if (value === null) return "null";
  if (Array.isArray(value)) return "array";
  return typeof value;
}

function requireRecord(value: unknown, what: string): Record<string, unknown> {
  if (!isRecord(value)) {
    throw new Error(`${what}: expected a JSON object, got ${kindOf(value)}`);
  }
  return value;
}

function requireString(data: Record<string, unknown>, key: string, what: string): string {
  const value = data[key];
  if (value === undefined || value === null) {
    throw new Error(`${what}: missing required field '${key}'`);
  }
  if (typeof value !== "string") {
    throw new Error(`${what}: field '${key}' must be a string, got ${kindOf(value)}`);
  }
  return value;
}

/** Optional string: missing or null gives null; any other value must be a string. */
function optionalString(data: Record<string, unknown>, key: string, what: string): string | null {
  const value = data[key];
  if (value === undefined || value === null) return null;
  if (typeof value !== "string") {
    throw new Error(`${what}: field '${key}' must be a string, got ${kindOf(value)}`);
  }
  return value;
}

function optionalBoolean(data: Record<string, unknown>, key: string, what: string): boolean {
  const value = data[key];
  if (value === undefined || value === null) return false;
  if (typeof value !== "boolean") {
    throw new Error(`${what}: field '${key}' must be a boolean, got ${kindOf(value)}`);
  }
  return value;
}

function requireNumber(data: Record<string, unknown>, key: string, what: string): number {
  const value = data[key];
  if (value === undefined || value === null) {
    throw new Error(`${what}: missing required field '${key}'`);
  }
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new Error(`${what}: field '${key}' must be a number, got ${kindOf(value)}`);
  }
  return value;
}

function optionalStringArray(data: Record<string, unknown>, key: string, what: string): string[] {
  const value = data[key];
  if (value === undefined || value === null) return [];
  if (!Array.isArray(value) || value.some((entry) => typeof entry !== "string")) {
    throw new Error(`${what}: field '${key}' must be an array of strings`);
  }
  return [...value];
}

export interface TaskPayout {
  readonly points_min: number;
  readonly points_max: number;
  readonly program: string | null;
  readonly project_eligible: boolean;
  readonly reasons: readonly string[];
}

export interface TaskFeedItem {
  readonly id: string;
  readonly project_id: string | null;
  readonly project_title: string | null;
  readonly type: string;
  readonly title: string;
  readonly status: string;
  readonly description: string | null;
  readonly priority: string | null;
  readonly source_type: string | null;
  readonly difficulty: string | null;
  readonly acceptance_criteria: string | null;
  readonly repo_url: string | null;
  readonly created_at: string | null;
  readonly claim_expires_at: string | null;
  readonly review_required: boolean;
  readonly blocked: boolean;
  readonly blocked_reason: string | null;
  readonly payout: TaskPayout | null;
}

export interface ClaimReply {
  readonly review_version?: number;
  readonly task_id: string;
  readonly status: string;
  readonly message: string | null;
  readonly branch: string | null;
  readonly claim_expires_at: string | null;
}

export function parseTaskPayout(value: unknown): TaskPayout {
  const data = requireRecord(value, "TaskPayout");
  return {
    points_min: requireNumber(data, "points_min", "TaskPayout"),
    points_max: requireNumber(data, "points_max", "TaskPayout"),
    program: optionalString(data, "program", "TaskPayout"),
    project_eligible: optionalBoolean(data, "project_eligible", "TaskPayout"),
    reasons: optionalStringArray(data, "reasons", "TaskPayout"),
  };
}

export function parseTaskFeedItem(value: unknown): TaskFeedItem {
  const data = requireRecord(value, "TaskFeedItem");
  const payout = data["payout"];
  return {
    id: requireString(data, "id", "TaskFeedItem"),
    project_id: optionalString(data, "project_id", "TaskFeedItem"),
    project_title: optionalString(data, "project_title", "TaskFeedItem"),
    type: requireString(data, "type", "TaskFeedItem"),
    title: requireString(data, "title", "TaskFeedItem"),
    status: requireString(data, "status", "TaskFeedItem"),
    description: optionalString(data, "description", "TaskFeedItem"),
    priority: optionalString(data, "priority", "TaskFeedItem"),
    source_type: optionalString(data, "source_type", "TaskFeedItem"),
    difficulty: optionalString(data, "difficulty", "TaskFeedItem"),
    acceptance_criteria: optionalString(data, "acceptance_criteria", "TaskFeedItem"),
    repo_url: optionalString(data, "repo_url", "TaskFeedItem"),
    created_at: optionalString(data, "created_at", "TaskFeedItem"),
    claim_expires_at: optionalString(data, "claim_expires_at", "TaskFeedItem"),
    review_required: optionalBoolean(data, "review_required", "TaskFeedItem"),
    blocked: optionalBoolean(data, "blocked", "TaskFeedItem"),
    blocked_reason: optionalString(data, "blocked_reason", "TaskFeedItem"),
    payout: payout === undefined || payout === null ? null : parseTaskPayout(payout),
  };
}

export function parseClaimReply(value: unknown): ClaimReply {
  const data = requireRecord(value, "ClaimReply");
  const version = data.review_version;
  if (version != null && (typeof version !== "number" || !Number.isSafeInteger(version) || version < 0)) {
    throw new Error("ClaimReply: 'review_version' must be a non-negative safe integer");
  }
  return {
    ...(version == null ? {} : { review_version: version }),
    task_id: requireString(data, "task_id", "ClaimReply"),
    status: requireString(data, "status", "ClaimReply"),
    message: optionalString(data, "message", "ClaimReply"),
    branch: optionalString(data, "branch", "ClaimReply"),
    claim_expires_at: optionalString(data, "claim_expires_at", "ClaimReply"),
  };
}

/** True only on a curated claim: a null branch grants no write access. */
export function hasWriteAccess(reply: ClaimReply): boolean {
  return typeof reply.branch === "string";
}
