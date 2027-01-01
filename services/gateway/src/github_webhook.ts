// Authenticates and inspects GitHub deliveries without performing task mutations.

import { createHmac, timingSafeEqual } from "node:crypto";
import type { FastifyInstance } from "fastify";
import {
  normalizePullRequest, PR_ACTIONS, publishGithubPullRequest, type GithubPullRequestDelivery,
  normalizeReviewResult, publishGithubReviewResult, type GithubReviewResultDelivery,
} from "./github_events.js";

export function verifyGithubSignature(body: Buffer, signature: unknown, secret: string): boolean {
  // Reject malformed signatures before converting their hex digest to bytes.
  if (typeof signature !== "string" || !/^sha256=[0-9a-f]{64}$/.test(signature)) {
    return false;
  }

  const expected = createHmac("sha256", secret).update(body).digest();
  const received = Buffer.from(signature.slice("sha256=".length), "hex");
  return timingSafeEqual(expected, received);
}

export async function registerGithubWebhookRoutes(
  app: FastifyInstance,
  options: { webhookSecret?: string; publishPullRequest?: (delivery: GithubPullRequestDelivery) => Promise<void>;
    publishReviewResult?: (delivery: GithubReviewResultDelivery) => Promise<void> },
) {
  const secret = options.webhookSecret ?? process.env.GITHUB_WEBHOOK_SECRET;
  const publish = options.publishPullRequest ?? publishGithubPullRequest;
  const publishResult = options.publishReviewResult ?? publishGithubReviewResult;

  // Preserve the original bytes inside this plugin for signature verification.
  app.removeContentTypeParser("application/json");
  app.addContentTypeParser("application/json", { parseAs: "buffer" }, (_request, body, done) => {
    done(null, body);
  });

  app.post("/hooks/github", async (request, reply) => {
    const event = request.headers["x-github-event"];
    const deliveryId = request.headers["x-github-delivery"];

    if (typeof event !== "string" || !event || typeof deliveryId !== "string" || !deliveryId) {
      return reply.code(400).send({ error: "Missing GitHub event or delivery header." });
    }

    if (!Buffer.isBuffer(request.body)) {
      return reply.code(400).send({ error: "Expected a JSON request body." });
    }

    // Fail closed if the webhook secret is missing and authenticate before parsing.
    if (!secret) {
      return reply.code(503).send({ error: "GitHub webhook is not configured." });
    }

    if (!verifyGithubSignature(request.body, request.headers["x-hub-signature-256"], secret)) {
      return reply.code(401).send({ error: "Invalid GitHub webhook signature." });
    }

    let payload: unknown;
    try {
      payload = JSON.parse(request.body.toString("utf8"));
    } catch {
      return reply.code(400).send({ error: "Invalid JSON body." });
    }

    if (typeof payload !== "object" || payload === null || Array.isArray(payload)) {
      return reply.code(400).send({ error: "Expected a JSON object." });
    }

    const action = (payload as Record<string, unknown>).action;
    const metadata = {
      event,
      delivery_id: deliveryId,
      action: typeof action === "string" ? action : undefined,
    };

    if (event === "pull_request" && typeof action === "string" && PR_ACTIONS.has(action)) {
      let delivery: GithubPullRequestDelivery;
      try {
        delivery = normalizePullRequest(deliveryId, payload);
      } catch {
        return reply.code(400).send({ error: "Invalid GitHub pull request payload." });
      }
      try {
        await publish(delivery);
      } catch {
        request.log.error(metadata, "Could not publish GitHub pull request event");
        return reply.code(503).send({ error: "GitHub event broker unavailable." });
      }
    }

    if (event === "workflow_run" || event === "pull_request_review") {
      let result: GithubReviewResultDelivery | null;
      try {
        result = normalizeReviewResult(deliveryId, event, payload);
      } catch {
        return reply.code(400).send({ error: "Invalid GitHub review result payload." });
      }
      if (result) {
        try {
          await publishResult(result);
        } catch {
          request.log.error(metadata, "Could not publish GitHub review result");
          return reply.code(503).send({ error: "GitHub event broker unavailable." });
        }
      }
    }

    request.log.info(metadata, "Received verified GitHub webhook");
    return reply.code(200).send({ received: true, ...metadata });
  });
}
