# How the services talk

The browser uses REST through the gateway and WebSockets for Chat. Backends use gRPC for requests and RabbitMQ for events. The tables below use the [shared message types](contracts.md).

## gRPC calls

Calls carry `x-correlation-id` and authenticate with the member's token or the calling service's credentials.

### Identity

| Caller | Call and input | Output |
| --- | --- | --- |
| Gateway | `SignInChannelI(verified_profile)` | `Session` |
| Gateway | `SignUp(email, password, display_name)` | `{pending_id, expires_at}` |
| Gateway | `VerifyOtp(pending_id, code)` | `Session` |
| Gateway | `SignInPassword(email, password)` | `Session` |
| Gateway | `Refresh(refresh_token)` / `SignOut(refresh_token)` | `Session` / `Empty` |
| All token verifiers | `GetSigningKeys()` | `{public_jwks}` |
| AI/MCP | `ExchangeCredential(credential, requested_scopes[])` | `AccessToken` |
| Tracker and Chat | `BatchGetMembers(member_ids[])` | `{cards[], missing_ids[]}` |
| Tracker and Chat | `ListChangedMembers(since?, cursor?)` | `{cards[], next_cursor?}` |
| Gateway | `SearchMembers(query, cursor?)` | `{cards[], next_cursor?}` |
| Gateway | `UpdateProfile(display_name?, avatar_url?)` | `Member` |
| Gateway | `SetMemberStatus(member_id, status)` / `SetAdminGrant(member_id, enabled)` | `Member` |
| Gateway | `CreatePat(name, scopes[], expires_at)` | `{pat_id, secret}` |
| Gateway | `ListPats()` / `RevokePat(pat_id)` | `{items[]}` with token metadata / `Empty` |

### Tracker

| Caller | Call and input | Output |
| --- | --- | --- |
| Gateway and AI | `ListProjects(cursor?)` / `GetProject(project_id)` | `{projects[], next_cursor?}` / `Project` |
| Gateway | `CreateProject(key, name, description, github_repo, lead_member_id)` | `Project` |
| Gateway | `UpdateProject(project_id, patch)` / `ArchiveProject(project_id)` | `Project` |
| Gateway | `SetProjectMember(project_id, member_id, role, active)` | `Membership` |
| Gateway | `ListProjectMembers(project_id)` | `{memberships[], cards[]}` |
| Gateway and AI | `GetCallerRoles(project_id?)` | `{platform_roles[], memberships[]}` |
| Gateway | `ListMilestones(project_id)` / `CreateMilestone(project_id, title, due_date)` | `{milestones[]}` / `Milestone` |
| Gateway | `UpdateMilestone(milestone_id, title?, due_date?)` | `Milestone` |
| Gateway and AI | `CreateTask(project_id, title, task_fields?)` / `GetTask(task_id or task_key)` | `TaskDetail` |
| Gateway and AI | `ListTasks(project_id?, filters?, cursor?)` | `{tasks[], next_cursor?}` |
| Gateway and AI | `SearchTasks(query, project_id?, cursor?)` | `{matches[], next_cursor?}` |
| Gateway and AI | `UpdateTask(task_id, patch, expected_version?)` / `Handoff(task_id, to_member_id, note)` | `TaskMutation` |
| Gateway and AI | `AddComment(task_id, body_md, visibility)` / `ListComments(task_id, cursor?)` | `Comment` / `{comments[], next_cursor?}` |
| Gateway and AI | `ListTimeline(task_id, cursor?)` | `{entries[], next_cursor?}` |
| Gateway | `MoveTask(task_id, state, board_position?, expected_version?)` | `TaskDetail` |
| Gateway | `SubmitForReview(task_id)` / `ApproveTask(task_id, approve_pr?)` | `TaskDetail` |
| AI and Actions via gateway | `GetReviewContext(task_id or task_key, head_sha?)` | `ReviewContext` |
| AI | `ListProjectActivity(project_id, since, cursor?)` | `{entries[], next_cursor?}` |
| Gateway | `ListInbox(cursor?)` / `MarkInboxRead(inbox_item_id)` | `{items[], next_cursor?}` / `Empty` |
| Nudge bot | `SendNudge(task_id, reason, message, run_id)` | `{inbox_item_id}` |
| Chat | `CanAccessChat(project_id, task_id?)` / `ResolveTaskKeys(keys[])` | `{allowed}` / `{task_id, key, url}[]` |

`ListTasks` filters by state, priority, assignee, label and due date. My Tasks takes the assignee from the token. Moving to In Review from the board or MCP follows the same rules as `SubmitForReview`.

### Chat and audit

| Caller | Call and input | Output |
| --- | --- | --- |
| Gateway | `ListChannels(cursor?)` / `ListMessages(channel_id, after_id?)` | `{channels[], next_cursor?}` / `{messages[]}` |
| Gateway | `OpenDm(member_id)` / `GetPresence(member_ids[])` | `{channel_id}` / `{presence[]}` |
| Standup bot | `PostMessage(channel_id or project_id, body_md, client_msg_id)` | `ChatMessage` |
| Actions via gateway | `RecordReviewRun(run, calls[])` | `{run_id}` |

## Events

The broker uses the `forge.events` topic exchange. Each event has its own ID, type, version and trace ID.

```proto
syntax = "proto3";

package forge.events.v1;

import "google/protobuf/any.proto";
import "google/protobuf/timestamp.proto";

message EventEnvelope {
  string event_id = 1;
  string event_type = 2;
  uint32 schema_version = 3;
  string subject_id = 4;
  string correlation_id = 5;
  google.protobuf.Timestamp occurred_at = 6;
  google.protobuf.Any payload = 7;
}
```

| Routing key | Producer → consumer | Payload and effect |
| --- | --- | --- |
| `member.created`, `member.updated` | Identity → Tracker, Chat | `MemberCard`. Apply the newest card. |
| `member.deactivated` | Identity → Tracker, Chat, Gateway, AI | `MemberCard, revoked_at`. Flag work, update display and presence, and invalidate outstanding access. |
| `project.created`, `project.updated`, `project.archived` | Tracker → Chat | `project_id, key, name, status`. Open, rename or archive a room. |
| `project.member_added`, `project.member_removed` | Tracker → Chat | `project_id, member_id, role`. Refresh affected room and thread subscriptions. |
| `task.created` | Tracker → Chat, AI | `task_id, project_id, key`. Prepare the thread and run triage. |
| `task.handed_off` | Tracker → Chat | `task_id, actor_id, assignee_id, handoff_id`. Refresh the thread. Tracker creates the developer's inbox notice as part of the handoff. |
| `task.submitted_for_review` | Tracker → Tracker GitHub worker | `task_id, actor_id, review_submission_id`. Start the PR workflow once a linked PR is available. |
| `task.pull_request_changed` | Tracker → Tracker GitHub worker | `task_id, project_id, key`. Recheck review readiness after a PR is linked or updated. |
| `task.approved` | Tracker → Tracker GitHub worker | `task_id, actor_id, approve_pr` and the linked PR's repo, number and head SHA when present. Send optional human approval through the App. |
| `github.pull_request` | Gateway → Tracker | `delivery_id, repo, pr_number, title, branch, head_sha, action, url`. Link the PR and update its state. |
| `github.check_suite` | Gateway → Tracker | `delivery_id, repo, head_sha, conclusion, url`. Add the check result to the timeline. |
| `github.pull_request_review` | Gateway → Tracker | `delivery_id, repo, pr_number, head_sha, review_id, summary, url`. Add the review summary and link. |

Identity and Tracker save events with the changes that caused them. Consumers use the event ID to ignore duplicates. The gateway verifies incoming GitHub webhooks. Tracker uses delivery IDs to catch repeats and the commit SHA to match review results.

The same correlation ID follows a request through gRPC, events, the timeline and agent logs.

## WebSocket messages

Chat verifies the Forge token before letting the browser join a channel. The browser sends messages, typing updates and read markers. Chat sends back messages with author cards, presence and unread counts.

## From In Review to Done

1. The developer submits the task. Tracker finds the linked PR by the task key in its title or branch.
2. The Tracker review worker reacts to either the submission or the PR-link notification. Once the task is In Review and a draft PR is linked, the worker signs an App JWT, exchanges it for a repository-scoped installation token, reads the PR through REST, and marks it ready through GraphQL. GitHub reports the new PR state by webhook. The ready_for_review event triggers Forge CI.
3. Actions runs tests, lint and build. After CI completes, the trusted review job sends the diff and acceptance criteria to the configured Gemini API and posts a `COMMENT` review with inline findings and a summary. The endpoint and model are configurable through environment variables. GitHub Actions secrets supply the API key.
4. Webhooks add the results and links to the timeline, including failed CI. A mentor approves in Forge to move the task to Done, with the option to approve the PR through the App.

The trusted review workflow reads criteria via the scoped Gateway `GET /integrations/github/review-input` → Tracker `GetReviewInput` RPC (not an unrestricted user credential). Signed `workflow_run` and `pull_request_review` deliveries become typed `github.review_result` Protobuf events. See [GitHub review](github-review.md) for setup and exact evidence handling.
