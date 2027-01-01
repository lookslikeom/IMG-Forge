// Maps HTTP task requests to Tracker calls, validates request bodies and translates errors into HTTP responses.

import { status, type ServiceError } from "@grpc/grpc-js";
import type { FastifyInstance, FastifyReply, FastifyRequest } from "fastify";
import { createTrackerClient } from "./tracker_client.js";

// Translate Tracker’s gRPC status codes into responses the HTTP client understands.
const httpStatus: Partial<Record<status, number>> = {
  [status.UNAUTHENTICATED]: 401,
  [status.PERMISSION_DENIED]: 403,
  [status.NOT_FOUND]: 404,
  [status.INVALID_ARGUMENT]: 400,
  [status.FAILED_PRECONDITION]: 409,
  [status.ABORTED]: 409,
  [status.UNAVAILABLE]: 503,
  [status.DEADLINE_EXCEEDED]: 504,
};

async function forward(
  request: Pick<FastifyRequest, "headers" | "id">,
  reply: FastifyReply,
  operation: (authorization: string, correlationId: string) => Promise<unknown>
) {
  reply.header("x-correlation-id", request.id);
  // Check the header format here. Tracker verifies the signature and applies project permissions.
  const authorization = request.headers.authorization;
  if (!authorization || !/^Bearer\s+\S+$/i.test(authorization)) {
    return reply.header("WWW-Authenticate", "Bearer").code(401).send({
      error: "A Bearer access token is required.",
    });
  }
  try {
    return await operation(authorization, request.id);
  } catch (error) {
    const rpcError = error as ServiceError;
    const code = httpStatus[rpcError.code];
    if (code === 401) reply.header("WWW-Authenticate", "Bearer");
    if (!code || code >= 500) {
      return reply.code(code ?? 502).send({ error: "Tracker could not complete the request." });
    }
    return reply.code(code).send({ error: rpcError.details });
  }
}

function isObject(body: unknown): body is Record<string, unknown> {
  return typeof body === "object" && body !== null && !Array.isArray(body);
}

export function registerTrackerRoutes(app: FastifyInstance) {
  const client = createTrackerClient();
  app.addHook("onClose", async () => client.close());

  // Only Tracker checks the separate, scoped workflow credential. No task mutation is exposed.
  app.get<{ Querystring: { repo?: string; pr_number?: string; head_sha?: string } }>(
    "/integrations/github/review-input",
    (request, reply) => forward(request, reply, async (auth, id) => {
      const { repo, pr_number, head_sha } = request.query;
      const number = pr_number === undefined ? 0 : Number(pr_number);
      if (typeof repo !== "string" || typeof head_sha !== "string"
          || (pr_number !== undefined && (typeof pr_number !== "string" || !/^\d+$/.test(pr_number)))
          || !Number.isInteger(number) || number < 0 || number > 2147483647) {
        return reply.code(400).send({ error: "Invalid review reference." });
      }
      reply.header("Cache-Control", "no-store");
      return client.getReviewInput(repo, number, head_sha, auth, id);
    })
  );

  app.get<{ Params: { taskKey: string } }>("/tasks/:taskKey", (request, reply) =>
    forward(request, reply, (auth, id) =>
      client.getTaskFromTracker(request.params.taskKey, auth, id)
    )
  );

  app.get<{ Params: { projectKey: string }; Querystring: { state?: string } }>(
    "/projects/:projectKey/tasks",
    (request, reply) => forward(request, reply, async (auth, id) => {
      const { state } = request.query;
      if (state !== undefined && typeof state !== "string") {
        return reply.code(400).send({ error: "Provide one state filter." });
      }
      return client.listTasks(request.params.projectKey, state, auth, id);
    })
  );

  app.post<{ Params: { projectKey: string } }>("/projects/:projectKey/tasks", (request, reply) =>
    forward(request, reply, async (auth, id) => {
      const body = request.body;
      if (!isObject(body) || Object.keys(body).some(key => !["title", "type", "due_date", "description_md", "acceptance_criteria_md", "priority"].includes(key))
        || typeof body.title !== "string" || typeof body.type !== "string"
        || (body.due_date != null && typeof body.due_date !== "string")
        || ["description_md", "acceptance_criteria_md", "priority"].some(key =>
          body[key] !== undefined && typeof body[key] !== "string")) {
        return reply.code(400).send({ error: "Send title, type, and optional due_date, description_md, acceptance_criteria_md and priority." });
      }
      const result = await client.createTask({
        project_key: request.params.projectKey,
        title: body.title,
        type: body.type,
        due_date: body.due_date ?? undefined,
        description_md: body.description_md as string | undefined,
        acceptance_criteria_md: body.acceptance_criteria_md as string | undefined,
        priority: body.priority as string | undefined,
      }, auth, id);
      reply.code(201);
      return result;
    })
  );

  app.patch<{ Params: { taskKey: string } }>("/tasks/:taskKey", (request, reply) =>
    forward(request, reply, async (auth, id) => {
      const body = request.body;
      if (!isObject(body)) return reply.code(400).send({ error: "Expected a JSON object." });
      // A handoff changes the assignee and records the note in one operation.
      const { expected_version, ...patch } = body;
      if (expected_version !== undefined &&
          (typeof expected_version !== "number" || !Number.isSafeInteger(expected_version) || expected_version < 1)) {
        return reply.code(400).send({ error: "expected_version must be a positive integer." });
      }
      const target = { task_key: request.params.taskKey, expected_version };
      if (Object.keys(patch).length === 2 && typeof patch.assignee_id === "string" &&
          typeof patch.handoff_note === "string") {
        const result = await client.updateTask({
          ...target, changes: { assignee_id: patch.assignee_id, handoff_note: patch.handoff_note },
        }, auth, id);
        return result.task;
      }
      if (Object.keys(patch).length === 1) {
        if (typeof patch.state === "string") {
          return client.moveTask({ ...target, state: patch.state }, auth, id);
        }
        if (typeof patch.due_date === "string") {
          const result = await client.updateTask({ ...target, due_date: patch.due_date }, auth, id);
          return result.task;
        }
        if (typeof patch.assignee_id === "string" || patch.assignee_id === null) {
          // An explicit null removes the assignment. An omitted field leaves it alone.
          const assignment = patch.assignee_id === null
            ? { clear_assignee: true }
            : { assignee_id: patch.assignee_id };
          const result = await client.updateTask({ ...target, ...assignment }, auth, id);
          return result.task;
        }
      }
      return reply.code(400).send({ error: "Send state, due_date, assignee_id with handoff_note, or a null assignee_id." });
    })
  );
}
