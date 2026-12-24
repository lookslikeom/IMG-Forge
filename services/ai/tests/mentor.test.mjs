// Exercise the real Gateway and MCP service with local credentials and a disposable demo task.

import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { randomUUID } from "node:crypto";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";

const endpoint = new URL(process.env.FORGE_MCP_URL ?? "http://127.0.0.1:3000/mcp");

async function connect(file) {
  const client = new Client({ name: "forge-integration", version: "1.0.0" });
  const authorization = "Bearer " + readFileSync(file, "utf8").trim();
  await client.connect(new StreamableHTTPClientTransport(endpoint, {
    requestInit: { headers: { authorization } },
  }));
  return client;
}

async function tool(client, name, args, denied = false) {
  const response = await client.callTool({ name, arguments: args });
  assert.equal(Boolean(response.isError), denied, response.content[0].text);
  return denied ? response.content[0].text : JSON.parse(response.content[0].text);
}

test("MCP rejects missing and invalid credentials", { skip: !process.env.FORGE_MCP_TEST }, async () => {
  for (const authorization of ["", "Bearer forge_pat_" + "x".repeat(43)]) {
    const response = await fetch(endpoint, {
      method: "POST",
      headers: { authorization, "content-type": "application/json", accept: "application/json, text/event-stream" },
      body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" }),
    });
    assert.equal(response.status, 401);
  }
});

test("mentor reads, creates, hands off, updates and comments through MCP", {
  skip: !process.env.FORGE_MCP_TEST, timeout: 60000,
}, async t => {
  const project_key = process.env.FORGE_TEST_PROJECT;
  const assignee_id = process.env.FORGE_TEST_DEVELOPER;
  const mentor = await connect(process.env.FORGE_MENTOR_PAT_FILE);
  t.after(() => mentor.close());
  const reader = await connect(process.env.FORGE_READ_PAT_FILE);
  t.after(() => reader.close());
  const developer = await connect(process.env.FORGE_DEVELOPER_PAT_FILE);
  t.after(() => developer.close());

  const tools = (await mentor.listTools()).tools.map(tool => tool.name);
  assert.deepEqual(tools.sort(), ["list_projects", "list_tasks", "my_tasks", "get_task", "search",
    "create_task", "update_task", "add_comment", "handoff"].sort());
  const projects = await tool(mentor, "list_projects", {});
  assert.ok(projects.projects.some(project => project.key === project_key));
  const title = "MCP workflow " + randomUUID().slice(0, 8);
  const { task_key } = await tool(mentor, "create_task", {
    project_key, title, type: "Chore", acceptance_criteria_md: "Verify the mentor workflow.",
  });
  console.log("Created", task_key);
  const first = await tool(reader, "get_task", { task_key });
  assert.equal(first.task.task.state, "Backlog");
  assert.match(await tool(reader, "update_task", { task_key, state: "Todo" }, true), /tasks:write/);
  assert.match(await tool(developer, "get_task", { task_key }, true), /access|permission/i);
  const handoff = await tool(mentor, "handoff", {
    task_key, assignee_id, note: "Please verify the task flow.", expected_version: 1,
  });
  assert.ok(handoff.handoff_id);
  assert.match(await tool(mentor, "update_task", { task_key, state: "Todo", expected_version: 1 }, true), /version/);
  const update = await tool(mentor, "update_task", {
    task_key, priority: "High", state: "Todo", expected_version: 2,
  });
  assert.equal(update.task.task.priority, "High");
  assert.equal(update.task.task.state, "Todo");
  const comment = await tool(mentor, "add_comment", {
    task_key, body_md: "Please check the acceptance criteria.", visibility: "internal",
  });
  const detail = await tool(mentor, "get_task", { task_key });
  assert.equal(detail.comments[0].comment_id, comment.comment_id);
  assert.equal(detail.task.task.assignee_id, assignee_id);
  assert.equal(detail.task.task.version, "3");
  assert.ok(detail.timeline.some(entry => entry.kind === "task.handed_off"));
  const list = await tool(mentor, "list_tasks", { project_key, state: "Todo", assignee_id });
  assert.ok(list.tasks.some(task => task.key === task_key));
  const mine = await tool(mentor, "my_tasks", { project_key });
  assert.ok(!mine.tasks.some(task => task.key === task_key));
  const search = await tool(mentor, "search", { query: title });
  assert.ok(search.matches.some(task => task.task_key === task_key));
  const prompt = await mentor.getPrompt({ name: "review_task", arguments: { task_id: detail.task.task.task_id } });
  assert.match(prompt.messages[0].content.text, /Verify the mentor workflow/);
  console.log("Verified", task_key, detail.task.task.state, "version", detail.task.task.version,
    "with", detail.comments.length, "comment and", detail.timeline.length, "timeline entries");
});
