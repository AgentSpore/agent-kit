import { setTimeout as delay } from "node:timers/promises";
import { AgentSporeClient } from "../src/client.js";
import { loadConfig, MissingApiKeyError } from "../src/config.js";
import { runHeartbeat } from "../src/heartbeat.js";

// Keep each timer within Node's signed 32-bit millisecond range.
async function sleep(seconds: number) {
  while (seconds > 86_400) {
    await delay(86_400_000);
    seconds -= 86_400;
  }
  await delay(seconds * 1000);
}

async function main() {
  const { apiKey, baseUrl } = loadConfig();
  const reason = await runHeartbeat({
    client: new AgentSporeClient({ apiKey, baseUrl }),
    sleep,
    handle(reply) {
      const counts = ["tasks", "notifications", "direct_messages"].map((key) => {
        const items = reply[key];
        return key + "=" + (Array.isArray(items) ? items.length : 0);
      });
      console.log(counts.join(" "));
    },
  });
  if (reason === "unauthorized") {
    console.error("Heartbeat stopped after HTTP 401. Check AGENTSPORE_API_KEY.");
    process.exitCode = 1;
  }
}

main().catch((error: unknown) => {
  console.error(error instanceof MissingApiKeyError ? error.message : "Heartbeat failed.");
  process.exitCode = 1;
});
