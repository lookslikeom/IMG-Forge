import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import test from "node:test";
import Fastify from "fastify";
import { registerGithubWebhookRoutes, verifyGithubSignature } from "../dist/github_webhook.js";

const secret = "local-test-secret";
const deliveryId = "72d3162e-cc78-11e3-81ab-4c9367dc0958";

async function makeApp(t, webhookSecret = secret, publishPullRequest = async () => {}) {
  const app = Fastify();
  app.post("/normal", async (request) => ({ body: request.body }));
  await app.register(registerGithubWebhookRoutes, { webhookSecret, publishPullRequest });
  t.after(() => app.close());
  return app;
}

function signedHeaders(payload) {
  return {
    "content-type": "application/json",
    "x-github-event": "pull_request",
    "x-github-delivery": deliveryId,
    "x-hub-signature-256": `sha256=${createHmac("sha256", secret).update(payload).digest("hex")}`,
  };
}

test("matches GitHub's published HMAC test vector", () => {
  assert.equal(verifyGithubSignature(
    Buffer.from("Hello, World!"),
    "sha256=757107ea0eb2509fc211221cce984b8a37570b6d7586c22c46f4379c8b043e17",
    "It's a Secret to Everybody",
  ), true);
});

function samplePullRequest() {
  return {
    action: "synchronize", repository: { full_name: "img/chakra" },
    pull_request: {
      number: 88, title: "CHK-144: Fix timetable", html_url: "https://github.com/img/chakra/pull/88",
      draft: true, state: "open", updated_at: "2026-12-31T00:00:00Z",
      head: { ref: "fix/chk-144-overlap", sha: "a".repeat(40) },
    },
  };
}

test("receives a signed event type, delivery ID, and action", async (t) => {
  const published = [];
  const app = await makeApp(t, secret, async (delivery) => { published.push(delivery); });
  const payload = JSON.stringify(samplePullRequest());
  const response = await app.inject({
    method: "POST",
    url: "/hooks/github",
    headers: signedHeaders(payload),
    payload,
  });
  assert.equal(response.statusCode, 200);
  assert.deepEqual(response.json(), {
    received: true,
    event: "pull_request",
    delivery_id: deliveryId,
    action: "synchronize",
  });
  assert.deepEqual(published, [{
    delivery_id: deliveryId, repo: "img/chakra", pr_number: 88, title: "CHK-144: Fix timetable",
    branch: "fix/chk-144-overlap", head_sha: "a".repeat(40), action: "synchronize",
    url: "https://github.com/img/chakra/pull/88", state: "draft", updated_at: "2026-12-31T00:00:00Z",
  }]);
});

test("rejects malformed PR metadata without publishing", async (t) => {
  const app = await makeApp(t, secret, async () => { assert.fail("Invalid event was published"); });
  const payload = JSON.stringify({ action: "opened" });
  const response = await app.inject({ method: "POST", url: "/hooks/github", headers: signedHeaders(payload), payload });
  assert.equal(response.statusCode, 400);
});

test("returns a failure when the event cannot be published", async (t) => {
  const app = await makeApp(t, secret, async () => { throw new Error("Broker unavailable"); });
  const payload = JSON.stringify(samplePullRequest());
  const response = await app.inject({ method: "POST", url: "/hooks/github", headers: signedHeaders(payload), payload });
  assert.equal(response.statusCode, 503);
});

test("rejects a missing delivery header", async (t) => {
  const app = await makeApp(t);
  const headers = signedHeaders("{}");
  delete headers["x-github-delivery"];
  const response = await app.inject({
    method: "POST",
    url: "/hooks/github",
    headers,
    payload: "{}",
  });
  assert.equal(response.statusCode, 400);
});

test("rejects malformed JSON", async (t) => {
  const app = await makeApp(t);
  const response = await app.inject({
    method: "POST",
    url: "/hooks/github",
    headers: signedHeaders("{"),
    payload: "{",
  });
  assert.equal(response.statusCode, 400);
});

test("rejects a non-object JSON payload", async (t) => {
  const app = await makeApp(t);
  const response = await app.inject({
    method: "POST",
    url: "/hooks/github",
    headers: signedHeaders("[]"),
    payload: "[]",
  });
  assert.equal(response.statusCode, 400);
});

test("rejects an unsigned delivery", async (t) => {
  const app = await makeApp(t);
  const headers = signedHeaders("{}");
  delete headers["x-hub-signature-256"];
  const response = await app.inject({ method: "POST", url: "/hooks/github", headers, payload: "{}" });
  assert.equal(response.statusCode, 401);
});

test("rejects a malformed signature", async (t) => {
  const app = await makeApp(t);
  const response = await app.inject({
    method: "POST", url: "/hooks/github",
    headers: { ...signedHeaders("{}"), "x-hub-signature-256": "sha256=abc" },
    payload: "{}",
  });
  assert.equal(response.statusCode, 401);
});

test("rejects a payload changed after signing", async (t) => {
  const app = await makeApp(t);
  const response = await app.inject({
    method: "POST", url: "/hooks/github",
    headers: signedHeaders('{"title":"CHK-144"}'),
    payload: '{"title":"CHK-145"}',
  });
  assert.equal(response.statusCode, 401);
});

test("rejects even a whitespace-only change to the original bytes", async (t) => {
  const app = await makeApp(t);
  const response = await app.inject({
    method: "POST", url: "/hooks/github",
    headers: signedHeaders('{"action":"opened"}'),
    payload: '{ "action": "opened" }',
  });
  assert.equal(response.statusCode, 401);
});

test("fails closed when no webhook secret is configured", async (t) => {
  const app = await makeApp(t, "");
  const response = await app.inject({
    method: "POST", url: "/hooks/github", headers: signedHeaders("{}"), payload: "{}",
  });
  assert.equal(response.statusCode, 503);
});

test("preserves ordinary JSON parsing outside the webhook plugin", async (t) => {
  const app = await makeApp(t);
  const response = await app.inject({
    method: "POST",
    url: "/normal",
    headers: { "content-type": "application/json" },
    payload: JSON.stringify({ title: "CHK-144" }),
  });
  assert.deepEqual(response.json(), { body: { title: "CHK-144" } });
});

function ciResult() {
  return {
    action: "completed", repository: { id: 12, full_name: "img/chakra" },
    workflow_run: {
      id: 123, run_attempt: 2, name: "Forge CI", path: ".github/workflows/forge-ci.yml",
      event: "pull_request", status: "completed", conclusion: "failure", head_sha: "a".repeat(40),
      pull_requests: [{ number: 88, head: { sha: "a".repeat(40) }, base: { repo: { id: 12 } } }],
    },
  };
}

async function resultApp(t, publishReviewResult) {
  const app = Fastify();
  await app.register(registerGithubWebhookRoutes, { webhookSecret: secret, publishReviewResult });
  t.after(() => app.close());
  return app;
}

async function deliverResult(app, event, data, unsigned = false) {
  const payload = JSON.stringify(data);
  const headers = { ...signedHeaders(payload), "x-github-event": event };
  if (unsigned) delete headers["x-hub-signature-256"];
  return app.inject({ method: "POST", url: "/hooks/github", headers, payload });
}

test("signed CI result is forwarded with the exact run attempt and head", async (t) => {
  const published = [];
  const app = await resultApp(t, async (event) => published.push(event));
  assert.equal((await deliverResult(app, "workflow_run", ciResult())).statusCode, 200);
  assert.equal(published.length, 1);
  assert.deepEqual(published[0], {
    delivery_id: deliveryId, repo: "img/chakra", pr_number: 88, head_sha: "a".repeat(40), kind: "ci",
    external_id: "123", run_attempt: 2, conclusion: "failure", summary: "",
    url: "https://github.com/img/chakra/actions/runs/123/attempts/2", ci_run_id: "123", proof: "",
  });
});

test("signed fork CI with no PR list uses the SHA-only reference; unrelated workflows ignored", async (t) => {
  const published = [];
  const app = await resultApp(t, async (event) => published.push(event));
  const data = ciResult();
  data.workflow_run.pull_requests = [];
  assert.equal((await deliverResult(app, "workflow_run", data)).statusCode, 200);
  assert.equal(published[0].pr_number, 0);
  data.workflow_run.name = "Other Workflow";
  assert.equal((await deliverResult(app, "workflow_run", data)).statusCode, 200);
  assert.equal(published.length, 1);
});

test("review webhook forwards only a marked Actions comment with exact commit", async (t) => {
  const published = [];
  const app = await resultApp(t, async (event) => published.push(event));
  const data = {
    action: "submitted", repository: { full_name: "img/chakra" }, pull_request: { number: 88 },
    review: { id: 456, state: "commented", commit_id: "a".repeat(40), user: { login: "github-actions[bot]" },
      body: `<!-- forge-review:v1 ci=123 attempt=2 sig=${"b".repeat(64)} -->\nReview summary` },
  };
  assert.equal((await deliverResult(app, "pull_request_review", data)).statusCode, 200);
  assert.equal(published[0].kind, "review");
  assert.equal(published[0].summary, "Review summary");
  assert.equal(published[0].ci_run_id, "123");
  data.review.user.login = "human";
  assert.equal((await deliverResult(app, "pull_request_review", data)).statusCode, 200);
  assert.equal(published.length, 1);
});

test("review result webhook verifies raw HMAC before publishing and reports broker failure", async (t) => {
  const app = await resultApp(t, async () => { throw new Error("Broker unavailable"); });
  assert.equal((await deliverResult(app, "workflow_run", ciResult(), true)).statusCode, 401);
  assert.equal((await deliverResult(app, "workflow_run", ciResult())).statusCode, 503);
});
