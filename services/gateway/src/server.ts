// Starts the Fastify Gateway, registers Tracker routes and answers local health checks.

import Fastify from "fastify";
import { randomUUID } from "node:crypto";
import { registerTrackerRoutes } from "./tracker_routes.js";
import { registerMcpRoute } from "./mcp_route.js";
import { registerGithubWebhookRoutes } from "./github_webhook.js";

const app = Fastify({
  logger: true,
  requestIdHeader: false,
  genReqId: () => randomUUID(),
  routerOptions: { ignoreTrailingSlash: true },
});

// Register the task routes before the server begins accepting requests.
registerTrackerRoutes(app);
registerMcpRoute(app);
app.register(registerGithubWebhookRoutes);

app.get("/health", async () => {
  return { status: "UP" };
});

try {
  await app.listen({
    port: Number(process.env.GATEWAY_PORT ?? 3000),
    host: "127.0.0.1",
  });
} catch (error) {
  app.log.error(error);
  process.exit(1);
}
