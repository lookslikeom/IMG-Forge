// Load the shared contracts and make bounded calls to Identity and Tracker.

import * as grpc from "@grpc/grpc-js";
import { loadSync } from "@grpc/proto-loader";
import { fileURLToPath } from "node:url";
import type { ProtoGrpcType as IdentityTypes } from "./generated/identity.js";
import type { ProtoGrpcType as TrackerTypes } from "./generated/tracker.js";
import type { AccessToken__Output } from "./generated/forge/identity/v1/AccessToken.js";
import type { TaskDetail__Output } from "./generated/forge/tracker/v1/TaskDetail.js";
import type { TaskMutation__Output } from "./generated/forge/tracker/v1/TaskMutation.js";
import type { ListProjectsResponse__Output } from "./generated/forge/tracker/v1/ListProjectsResponse.js";
import type { ListTasksResponse__Output } from "./generated/forge/tracker/v1/ListTasksResponse.js";
import type { SearchTasksResponse__Output } from "./generated/forge/tracker/v1/SearchTasksResponse.js";
import type { Comment__Output } from "./generated/forge/tracker/v1/Comment.js";
import type { AddCommentRequest } from "./generated/forge/tracker/v1/AddCommentRequest.js";
import type { ListTasksRequest } from "./generated/forge/tracker/v1/ListTasksRequest.js";
import type { SearchTasksRequest } from "./generated/forge/tracker/v1/SearchTasksRequest.js";
import type { CreateTaskRequest } from "./generated/forge/tracker/v1/CreateTaskRequest.js";
import type { UpdateTaskRequest } from "./generated/forge/tracker/v1/UpdateTaskRequest.js";
import type { HandoffRequest } from "./generated/forge/tracker/v1/HandoffRequest.js";
import type { MoveTaskRequest } from "./generated/forge/tracker/v1/MoveTaskRequest.js";

function load(name: string) {
  const path = fileURLToPath(new URL(
    `../../../forge-contracts/proto/forge/${name}/v1/${name}.proto`, import.meta.url
  ));
  return grpc.loadPackageDefinition(loadSync(path, {
    keepCase: true, longs: String, defaults: true, arrays: true,
  }));
}

const identityProto = load("identity") as unknown as IdentityTypes;
const trackerProto = load("tracker") as unknown as TrackerTypes;
const identity = new identityProto.forge.identity.v1.IdentityService(
  process.env.IDENTITY_GRPC_ADDRESS ?? "127.0.0.1:9091", grpc.credentials.createInsecure()
);
const tracker = new trackerProto.forge.tracker.v1.TrackerService(
  process.env.TRACKER_GRPC_ADDRESS ?? "127.0.0.1:9092", grpc.credentials.createInsecure()
);

function call<T>(send: (options: grpc.CallOptions, done: grpc.requestCallback<T>) => void) {
  return new Promise<T>((resolve, reject) => {
    send({ deadline: Date.now() + 8000 }, (error, value) => {
      if (error) reject(error);
      else if (value === undefined) reject(new Error("Missing service response"));
      else resolve(value);
    });
  });
}

export function exchange(credential: string, id: string) {
  const metadata = new grpc.Metadata();
  metadata.set("x-correlation-id", id);
  return call<AccessToken__Output>((options, done) =>
    identity.ExchangeCredential({ credential }, metadata, options, done));
}

export function taskClient(token: string, id: string) {
  // The PAT stays with Identity and the MCP service. Tracker receives only the signed grant.
  const metadata = new grpc.Metadata();
  metadata.set("authorization", `Bearer ${token}`);
  metadata.set("x-correlation-id", id);
  return {
    projects: (cursor?: string) => call<ListProjectsResponse__Output>((options, done) =>
      tracker.ListProjects({ cursor }, metadata, options, done)),
    list: (input: ListTasksRequest) => call<ListTasksResponse__Output>((options, done) =>
      tracker.ListTasks(input, metadata, options, done)),
    get: (input: { task_key: string } | { task_id: string }) =>
      call<TaskDetail__Output>((options, done) => tracker.GetTask(input, metadata, options, done)),
    search: (input: SearchTasksRequest) => call<SearchTasksResponse__Output>((options, done) =>
      tracker.SearchTasks(input, metadata, options, done)),
    create: (input: CreateTaskRequest) => call<TaskDetail__Output>((options, done) =>
      tracker.CreateTask(input, metadata, options, done)),
    update: (input: UpdateTaskRequest) => call<TaskMutation__Output>((options, done) =>
      tracker.UpdateTask(input, metadata, options, done)),
    move: (input: MoveTaskRequest) => call<TaskDetail__Output>((options, done) =>
      tracker.MoveTask(input, metadata, options, done)),
    comment: (input: AddCommentRequest) => call<Comment__Output>((options, done) =>
      tracker.AddComment(input, metadata, options, done)),
    handoff: (input: HandoffRequest) => call<TaskMutation__Output>((options, done) =>
      tracker.Handoff(input, metadata, options, done)),
  };
}
