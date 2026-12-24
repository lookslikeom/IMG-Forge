// Forward MCP traffic to the AI service while preserving protocol headers and the caller’s PAT.

import type { FastifyInstance } from "fastify";

const endpoint = process.env.MCP_SERVICE_URL ?? "http://127.0.0.1:3001/mcp";

export function registerMcpRoute(app: FastifyInstance) {
  app.route({
    method: ["GET", "POST", "DELETE"],
    url: "/mcp",
    async handler(request, reply) {
      const headers = new Headers({ "x-correlation-id": request.id });
      for (const key of ["authorization", "accept", "content-type", "mcp-protocol-version", "origin"]) {
        const value = request.headers[key];
        if (typeof value === "string") headers.set(key, value);
      }
      reply.header("x-correlation-id", request.id);
      try {
        const upstream = await fetch(endpoint, {
          method: request.method, headers, redirect: "error", signal: AbortSignal.timeout(25000),
          body: request.method === "POST" ? JSON.stringify(request.body) : undefined,
        });
        reply.code(upstream.status);
        for (const key of ["content-type", "www-authenticate", "allow", "cache-control"]) {
          const value = upstream.headers.get(key);
          if (value) reply.header(key, value);
        }
        const bytes = Buffer.from(await upstream.arrayBuffer());
        return bytes.length ? reply.send(bytes) : reply.send();
      } catch {
        return reply.code(503).send({ error: "MCP service unavailable." });
      }
    },
  });
}
