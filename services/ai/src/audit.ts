// Record tool outcomes in the AI service’s database without saving credentials or task contents.

import { randomUUID } from "node:crypto";
import { Pool } from "pg";

const pool = new Pool({
  connectionString: process.env.AGENTLOG_DATABASE_URL,
  database: process.env.AGENTLOG_DATABASE_URL ? undefined : "agentlog_db",
  connectionTimeoutMillis: 3000,
});

export async function prepareAudit() {
  await pool.query(`
    CREATE TABLE IF NOT EXISTS mcp_call (
      id UUID PRIMARY KEY, caller_id UUID NOT NULL, tool TEXT NOT NULL,
      result TEXT NOT NULL, correlation_id TEXT NOT NULL,
      recorded_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
  `);
}

export async function startAudit(caller: string, tool: string, requestId: string) {
  const id = randomUUID();
  await pool.query(
    "INSERT INTO mcp_call (id, caller_id, tool, result, correlation_id) VALUES ($1,$2,$3,'started',$4)",
    [id, caller, tool, requestId]
  );
  return async (result: string) => {
    await pool.query("UPDATE mcp_call SET result = $1 WHERE id = $2", [result, id]);
  };
}
