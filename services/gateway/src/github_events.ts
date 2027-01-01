// Normalize GitHub metadata and publish a shared Protobuf event to Tracker.

import { loadSync, type MessageTypeDefinition } from "@grpc/proto-loader";
import { connect } from "amqplib";
import { fileURLToPath } from "node:url";

export interface GithubPullRequestDelivery {
  delivery_id: string;
  repo: string;
  pr_number: number;
  title: string;
  branch: string;
  head_sha: string;
  action: string;
  url: string;
  state: string;
  updated_at: string;
}

export const PR_ACTIONS = new Set([
  "opened", "synchronize", "edited", "reopened", "ready_for_review", "converted_to_draft", "closed",
]);

function object(value: unknown): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new Error("Expected an object in the GitHub payload.");
  }
  return value as Record<string, unknown>;
}

export function normalizePullRequest(deliveryId: string, body: unknown): GithubPullRequestDelivery {
  const payload = object(body);
  const repository = object(payload.repository);
  const pr = object(payload.pull_request);
  const head = object(pr.head);
  const repo = repository.full_name;
  const number = pr.number;
  const title = pr.title;
  const branch = head.ref;
  const sha = head.sha;
  const url = pr.html_url;
  const updated = pr.updated_at;
  const action = payload.action;

  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(deliveryId)
    || typeof repo !== "string" || repo.length > 255 || !/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repo)
    || typeof number !== "number" || !Number.isInteger(number) || number < 1 || number > 2147483647
    || typeof title !== "string" || typeof branch !== "string"
    || typeof sha !== "string" || !/^(?:[0-9a-f]{40}|[0-9a-f]{64})$/.test(sha)
    || typeof url !== "string" || url.toLowerCase() !== `https://github.com/${repo}/pull/${number}`.toLowerCase()
    || typeof action !== "string" || !PR_ACTIONS.has(action)
    || typeof updated !== "string" || !Number.isFinite(Date.parse(updated))
    || (pr.state !== "open" && pr.state !== "closed") || typeof pr.draft !== "boolean") {
    throw new Error("Invalid pull request metadata.");
  }

  return {
    delivery_id: deliveryId, repo, pr_number: number, title, branch, head_sha: sha,
    action, url, updated_at: updated,
    state: pr.merged === true ? "merged" : pr.state === "closed" ? "closed" : pr.draft ? "draft" : "open",
  };
}

const definitions = loadSync(fileURLToPath(new URL(
  "../../../forge-contracts/proto/forge/events/v1/events.proto", import.meta.url,
)), { keepCase: true });

const payloadType = definitions["forge.events.v1.GithubPullRequestEvent"] as MessageTypeDefinition<object, object>;
const envelopeType = definitions["forge.events.v1.EventEnvelope"] as MessageTypeDefinition<object, object>;

export function encodeGithubPullRequest(delivery: GithubPullRequestDelivery): Buffer {
  const { delivery_id, ...payload } = delivery;
  const now = Date.now();
  return envelopeType.serialize({
    event_id: delivery_id, event_type: "github.pull_request", schema_version: 1,
    subject_id: `${payload.repo}#${payload.pr_number}`, correlation_id: delivery_id,
    occurred_at: { seconds: Math.floor(now / 1000), nanos: (now % 1000) * 1000000 },
    payload: {
      type_url: "type.googleapis.com/forge.events.v1.GithubPullRequestEvent",
      value: payloadType.serialize(payload),
    },
  });
}

export async function publishGithubPullRequest(delivery: GithubPullRequestDelivery): Promise<void> {
  const connection = await connect(process.env.RABBITMQ_URL ?? "amqp://127.0.0.1:5672/%2F", { timeout: 4000 });
  try {
    const channel = await connection.createConfirmChannel();
    try {
      const exchange = "forge.events";
      const queue = "forge.tracker.github";
      await channel.assertExchange(exchange, "topic", { durable: true });
      await channel.assertQueue(queue, { durable: true });
      await channel.bindQueue(queue, exchange, "github.pull_request");
      channel.publish(exchange, "github.pull_request", encodeGithubPullRequest(delivery), {
        persistent: true, mandatory: true, messageId: delivery.delivery_id,
        correlationId: delivery.delivery_id, contentType: "application/x-protobuf",
      });
      await channel.waitForConfirms();
    } finally {
      await channel.close();
    }
  } finally {
    await connection.close();
  }
}

// Results are separate from PR metadata because they identify a run/review and a SHA.
export interface GithubReviewResultDelivery {
  delivery_id: string;
  repo: string;
  pr_number: number;
  head_sha: string;
  kind: "ci" | "review";
  external_id: string;
  run_attempt: number;
  conclusion: string;
  summary: string;
  url: string;
  ci_run_id: string;
  proof: string;
}

function validId(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0;
}

const CI_CONCLUSIONS = new Set([
  "success", "failure", "cancelled", "skipped", "neutral", "timed_out",
  "action_required", "stale", "startup_failure",
]);

// Return null for unrelated GitHub events; throw for malformed Forge evidence.
export function normalizeReviewResult(
  deliveryId: string, event: string, body: unknown,
): GithubReviewResultDelivery | null {
  const payload = object(body);
  if (event === "workflow_run" && payload.action !== "completed") return null;
  if (event === "pull_request_review" && payload.action !== "submitted") return null;
  if (event !== "workflow_run" && event !== "pull_request_review") return null;
  const repo = object(payload.repository).full_name;
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(deliveryId)
    || typeof repo !== "string" || repo.length > 255 || !/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repo)) {
    throw new Error("Invalid GitHub result reference.");
  }

  if (event === "workflow_run") {
    const run = object(payload.workflow_run);
    if (run.name !== "Forge CI" || typeof run.path !== "string" || run.path.split("@")[0] !== ".github/workflows/forge-ci.yml"
      || run.event !== "pull_request") return null;
    if (!validId(run.id) || !validId(run.run_attempt) || run.run_attempt > 2147483647
      || run.status !== "completed" || typeof run.conclusion !== "string" || !CI_CONCLUSIONS.has(run.conclusion)
      || typeof run.head_sha !== "string" || !/^(?:[0-9a-f]{40}|[0-9a-f]{64})$/.test(run.head_sha)) {
      throw new Error("Invalid CI result.");
    }
    const prs = run.pull_requests;
    if (!Array.isArray(prs)) throw new Error("Invalid CI PR list.");
    const candidates = prs.map(object).filter(pr => {
      const base = object(object(pr.base).repo);
      const sameRepo = (typeof base.full_name === "string" && base.full_name.toLowerCase() === repo.toLowerCase())
        || (validId(base.id) && base.id === object(payload.repository).id)
        || (typeof base.url === "string" && base.url.toLowerCase() === `https://api.github.com/repos/${repo}`.toLowerCase());
      return object(pr.head).sha === run.head_sha && sameRepo;
    });
    // A nonempty but unrelated or ambiguous set must not fall back to SHA-only matching.
    if (candidates.length > 1 || (prs.length > 0 && candidates.length === 0)) return null;
    const number = candidates.length === 1 ? candidates[0].number : 0;
    if (number !== 0 && (!validId(number) || number > 2147483647)) throw new Error("Invalid CI PR number.");
    return {
      delivery_id: deliveryId, repo, pr_number: number, head_sha: run.head_sha, kind: "ci",
      external_id: String(run.id), run_attempt: run.run_attempt, conclusion: run.conclusion,
      summary: "", url: `https://github.com/${repo}/actions/runs/${run.id}/attempts/${run.run_attempt}`,
      ci_run_id: String(run.id), proof: "",
    };
  }

  const review = object(payload.review);
  if (review.state !== "commented" || typeof review.body !== "string"
    || object(review.user).login !== "github-actions[bot]") return null;
  const match = /^<!-- forge-review:v1 ci=([1-9]\d{0,18}) attempt=([1-9]\d{0,9}) sig=([0-9a-f]{64}) -->\n([\s\S]+)$/.exec(review.body);
  if (!match) return null;
  const number = object(payload.pull_request).number;
  const attempt = Number(match[2]);
  if (!validId(number) || number > 2147483647 || !validId(review.id) || attempt > 2147483647
    || typeof review.commit_id !== "string" || !/^(?:[0-9a-f]{40}|[0-9a-f]{64})$/.test(review.commit_id)
    || Array.from(match[4]).length > 12000) throw new Error("Invalid AI review result.");
  return {
    delivery_id: deliveryId, repo, pr_number: number, head_sha: review.commit_id, kind: "review",
    external_id: String(review.id), run_attempt: attempt, conclusion: "commented",
    summary: match[4], url: `https://github.com/${repo}/pull/${number}#pullrequestreview-${review.id}`,
    ci_run_id: match[1], proof: match[3],
  };
}

const resultType = definitions["forge.events.v1.GithubReviewResultEvent"] as MessageTypeDefinition<object, object>;

export function encodeGithubReviewResult(delivery: GithubReviewResultDelivery): Buffer {
  const { delivery_id, ...payload } = delivery;
  const now = Date.now();
  return envelopeType.serialize({
    event_id: delivery_id, event_type: "github.review_result", schema_version: 1,
    subject_id: `${payload.repo}#${payload.pr_number}`, correlation_id: delivery_id,
    occurred_at: { seconds: Math.floor(now / 1000), nanos: (now % 1000) * 1000000 },
    payload: {
      type_url: "type.googleapis.com/forge.events.v1.GithubReviewResultEvent",
      value: resultType.serialize(payload),
    },
  });
}

export async function publishGithubReviewResult(delivery: GithubReviewResultDelivery): Promise<void> {
  const connection = await connect(process.env.RABBITMQ_URL ?? "amqp://127.0.0.1:5672/%2F", { timeout: 4000 });
  try {
    const channel = await connection.createConfirmChannel();
    try {
      await channel.assertExchange("forge.events", "topic", { durable: true });
      await channel.assertQueue("forge.tracker.github", { durable: true });
      await channel.bindQueue("forge.tracker.github", "forge.events", "github.review_result");
      channel.publish("forge.events", "github.review_result", encodeGithubReviewResult(delivery), {
        persistent: true, mandatory: true, messageId: delivery.delivery_id,
        correlationId: delivery.delivery_id, contentType: "application/x-protobuf",
      });
      await channel.waitForConfirms();
    } finally {
      await channel.close();
    }
  } finally {
    await connection.close();
  }
}
