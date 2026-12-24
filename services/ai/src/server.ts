// Authenticate each Streamable HTTP request and give the MCP SDK a fresh, request-local server.

import { createServer as httpServer } from "node:http";
import { randomUUID } from "node:crypto";
import { status, type ServiceError } from "@grpc/grpc-js";
import { StreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/streamableHttp.js";
import { createServer } from "./tools.js";
import { exchange } from "./clients.js";
import { prepareAudit } from "./audit.js";

const origins = new Set((process.env.MCP_ALLOWED_ORIGINS ?? "").split(",").filter(Boolean));
await prepareAudit();

const app = httpServer(async (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  if (req.url !== "/mcp") {
    res.writeHead(404).end();
    return;
  }
  if (req.headers.origin && !origins.has(req.headers.origin)) {
    res.writeHead(403).end();
    return;
  }
  const credential = /^Bearer (forge_pat_[A-Za-z0-9_-]{43})$/i.exec(req.headers.authorization ?? "");
  if (!credential) {
    res.writeHead(401, { "WWW-Authenticate": "Bearer" }).end();
    return;
  }
  const id = req.headers["x-correlation-id"];
  const requestId = typeof id === "string" && /^[a-zA-Z0-9_-]{1,128}$/.test(id) ? id : randomUUID();
  let grant;
  try {
    grant = await exchange(credential[1], requestId);
  } catch (error) {
    if ((error as ServiceError).code === status.UNAUTHENTICATED) {
      res.writeHead(401, { "WWW-Authenticate": "Bearer" }).end();
    } else {
      res.writeHead(503).end();
    }
    return;
  }

  // A stateless transport avoids sharing the caller’s credentials between requests.
  const server = createServer(grant, requestId);
  const transport = new StreamableHTTPServerTransport({
    sessionIdGenerator: undefined, enableJsonResponse: true,
  });
  res.once("close", () => { void server.close(); });
  try {
    await server.connect(transport);
    await transport.handleRequest(req, res);
  } catch {
    if (!res.headersSent) res.writeHead(500);
    res.end();
  }
});

app.listen(Number(process.env.MCP_PORT ?? 3001), "127.0.0.1", () => {
  console.log("Forge MCP server listening on loopback");
});
