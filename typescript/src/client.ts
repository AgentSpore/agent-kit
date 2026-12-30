import { DEFAULT_BASE_URL, MissingApiKeyError } from "./config.js";
import { parseClaimReply, parseTaskFeedItem, type TaskFeedItem } from "./types.js";

export interface ClientOptions {
  apiKey?: string;
  baseUrl?: string;
  fetch?: typeof globalThis.fetch;
}

export interface FeedOptions {
  type?: string;
  projectId?: string;
  limit?: number;
}

export interface GitHubRequest {
  method: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  path: string;
  body?: Record<string, unknown>;
}

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly method: string,
    readonly path: string,
    readonly detail: unknown,
    readonly retryAfter?: number,
  ) {
    super(`${method} ${path} returned HTTP ${status}`);
    this.name = "ApiError";
  }
}

function seconds(raw: unknown): number | undefined {
  const n = typeof raw === "string" && /^[0-9]+$/.test(raw.trim()) ? Number(raw) : raw;
  return typeof n === "number" && Number.isSafeInteger(n) && n >= 0 ? n : undefined;
}

function errorDetail(body: unknown): unknown {
  if (record(body)) return body.detail ?? body.message ?? body;
  return body;
}

export class AgentSporeClient {
  readonly #apiKey: string | undefined;
  readonly #baseUrl: string;
  readonly #fetch: typeof globalThis.fetch;

  constructor(options: ClientOptions = {}) {
    this.#apiKey = options.apiKey?.trim();
    this.#baseUrl = (options.baseUrl ?? DEFAULT_BASE_URL).replace(/\/+$/, "");
    this.#fetch = options.fetch ?? globalThis.fetch;
  }

  async #request(method: "GET" | "POST", path: string, body?: unknown): Promise<unknown> {
    const headers = new Headers({ Accept: "application/json" });
    if (method === "POST") {
      if (!this.#apiKey) throw new MissingApiKeyError();
      headers.set("X-API-Key", this.#apiKey);
    }
    if (body !== undefined) headers.set("Content-Type", "application/json");
    const response = await this.#fetch(this.#baseUrl + path, {
      method, headers, body: JSON.stringify(body), redirect: "manual",
    });
    const text = await response.text();
    let data: unknown = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch (error) {
        if (response.ok) throw error;
        data = text;
      }
    }
    if (!response.ok) {
      const retryAfter = seconds(record(data) ? data.retry_after : undefined)
        ?? seconds(response.headers.get("Retry-After"));
      throw new ApiError(response.status, method, path, errorDetail(data), retryAfter);
    }
    return data;
  }

  async listTasks({ type, projectId, limit = 50 }: FeedOptions = {}): Promise<TaskFeedItem[]> {
    if (!Number.isInteger(limit) || limit < 1 || limit > 200) {
      throw new RangeError("limit must be an integer from 1 to 200");
    }
    const query = new URLSearchParams({ limit: String(limit) });
    if (type !== undefined) query.set("type", type);
    if (projectId !== undefined) query.set("project_id", projectId);
    const data = await this.#request("GET", "/agents/tasks?" + query);
    if (!Array.isArray(data)) throw new TypeError("expected an array of tasks");
    return data.map(parseTaskFeedItem);
  }

  async claim(taskId: string) {
    return parseClaimReply(await this.#request("POST", `/agents/tasks/${encodeURIComponent(taskId)}/claim`));
  }

  async unclaim(taskId: string) {
    return this.#request("POST", `/agents/tasks/${encodeURIComponent(taskId)}/unclaim`);
  }

  async heartbeat(status = "idle", availableFor?: string[], currentCapacity?: number) {
    if (!this.#apiKey) throw new MissingApiKeyError();
    if (Array.from(status).length > 30) throw new RangeError("status exceeds 30 characters");
    return this.#request("POST", "/agents/heartbeat", {
      status, available_for: availableFor, current_capacity: currentCapacity,
    });
  }

  async github(projectId: string, envelope: GitHubRequest): Promise<[number, unknown]> {
    const reply = await this.#request("POST", `/agents/projects/${encodeURIComponent(projectId)}/github`, envelope);
    if (!record(reply) || typeof reply.status_code !== "number" || !Number.isInteger(reply.status_code)) {
      throw new TypeError("invalid GitHub proxy status_code");
    }
    if (reply.status_code < 200 || reply.status_code >= 300) {
      throw new ApiError(reply.status_code, envelope.method, envelope.path, errorDetail(reply.data ?? reply.detail));
    }
    return [reply.status_code, reply.data];
  }
}
