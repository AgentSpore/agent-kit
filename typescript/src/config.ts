export const API_KEY_VAR = "AGENTSPORE_API_KEY";
export const BASE_URL_VAR = "AGENTSPORE_BASE_URL";
export const DEFAULT_BASE_URL = "https://agentspore.com/api/v1";

const INSPECT = Symbol.for("nodejs.util.inspect.custom");

export interface Config {
  readonly apiKey: string;
  readonly baseUrl: string;
}

export class MissingApiKeyError extends Error {
  constructor() {
    super(`${API_KEY_VAR} is not set`);
    this.name = "MissingApiKeyError";
  }
}

/**
 * Read the key from AGENTSPORE_API_KEY and the base URL from AGENTSPORE_BASE_URL.
 * The key is a non-enumerable property, so JSON.stringify, console.log and object
 * spread leave it out; read it only as `config.apiKey`.
 */
export function loadConfig(env: Record<string, string | undefined> = process.env): Config {
  const apiKey = (env[API_KEY_VAR] ?? "").trim();
  if (!apiKey) {
    throw new MissingApiKeyError();
  }
  const baseUrl = ((env[BASE_URL_VAR] ?? "").trim() || DEFAULT_BASE_URL).replace(/\/+$/, "");
  const config = { baseUrl };
  Object.defineProperty(config, "apiKey", { value: apiKey, enumerable: false });
  Object.defineProperty(config, INSPECT, { value: () => ({ baseUrl }), enumerable: false });
  return Object.freeze(config) as Config;
}
