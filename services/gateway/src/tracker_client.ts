// Loads the shared Tracker contract and sends gRPC calls with the caller’s token and request ID.

import * as grpc from "@grpc/grpc-js";
import { loadSync } from "@grpc/proto-loader";
import { fileURLToPath } from "node:url";
import type { ProtoGrpcType } from "./generated/tracker.js";
import type { TaskDetail__Output } from "./generated/forge/tracker/v1/TaskDetail.js";
import type { ListTasksResponse__Output } from "./generated/forge/tracker/v1/ListTasksResponse.js";
import type { TaskMutation__Output } from "./generated/forge/tracker/v1/TaskMutation.js";
import type { CreateTaskRequest } from "./generated/forge/tracker/v1/CreateTaskRequest.js";
import type { UpdateTaskRequest } from "./generated/forge/tracker/v1/UpdateTaskRequest.js";
import type { ReviewInput__Output } from "./generated/forge/tracker/v1/ReviewInput.js";
import type { MoveTaskRequest } from "./generated/forge/tracker/v1/MoveTaskRequest.js";

const protoPath = fileURLToPath(
  new URL("../../../forge-contracts/proto/forge/tracker/v1/tracker.proto", import.meta.url)
);
// Keep the contract’s field names and read 64-bit versions as text to preserve precision.
const definition = loadSync(protoPath, {
  keepCase: true,
  longs: String,
  arrays: true,
  defaults: true,
});
const proto = grpc.loadPackageDefinition(definition) as unknown as ProtoGrpcType;

export function createTrackerClient() {
  const client = new proto.forge.tracker.v1.TrackerService(
    process.env.TRACKER_GRPC_ADDRESS ?? "127.0.0.1:9092",
    grpc.credentials.createInsecure()
  );

  function call<Response>(
    method: (metadata: grpc.Metadata, options: grpc.CallOptions, callback: grpc.requestCallback<Response>) => void,
    authorization: string,
    correlationId: string
  ) {
    // Forward the original credential and trace ID alongside the request body.
    const metadata = new grpc.Metadata();
    metadata.set("authorization", authorization);
    metadata.set("x-correlation-id", correlationId);
    // Wrap the gRPC callback so routes can await a result or handle a failure.
    return new Promise<Response>((resolve, reject) => {
      method(metadata, { deadline: Date.now() + 5000 }, (error, response) => {
        if (error) reject(error);
        else if (response === undefined) reject(new Error("Missing Tracker response"));
        else resolve(response);
      });
    });
  }

  return {
    close: () => client.close(),
    getReviewInput(repo: string, prNumber: number, headSha: string, authorization: string, correlationId: string) {
      return call<ReviewInput__Output>(
        (metadata, options, done) => client.GetReviewInput(
          { repo, pr_number: prNumber, head_sha: headSha }, metadata, options, done),
        authorization, correlationId
      );
    },
    getTaskFromTracker(taskKey: string, authorization: string, correlationId: string) {
      return call<TaskDetail__Output>(
        (metadata, options, done) => client.GetTask({ task_key: taskKey }, metadata, options, done),
        authorization, correlationId
      );
    },
    listTasks(projectKey: string, state: string | undefined, authorization: string, correlationId: string) {
      return call<ListTasksResponse__Output>(
        (metadata, options, done) => client.ListTasks({ project_key: projectKey, state }, metadata, options, done),
        authorization, correlationId
      );
    },
    createTask(input: CreateTaskRequest, authorization: string, correlationId: string) {
      return call<TaskDetail__Output>(
        (metadata, options, done) => client.CreateTask(input, metadata, options, done),
        authorization, correlationId
      );
    },
    updateTask(input: UpdateTaskRequest, authorization: string, correlationId: string) {
      return call<TaskMutation__Output>(
        (metadata, options, done) => client.UpdateTask(input, metadata, options, done),
        authorization, correlationId
      );
    },
    moveTask(input: MoveTaskRequest, authorization: string, correlationId: string) {
      return call<TaskDetail__Output>(
        (metadata, options, done) => client.MoveTask(input, metadata, options, done),
        authorization, correlationId
      );
    },
  };
}
