# Shared contracts

## Member comes first

Identity owns `Member`. Tracker and Chat use `MemberCard` for display and keep member IDs in their records.

```proto
syntax = "proto3";

package forge.identity.v1;

enum Role {
  ROLE_UNSPECIFIED = 0;
  ROLE_ADMIN = 1;
  ROLE_MENTOR = 2;
  ROLE_DEVELOPER = 3;
}

enum MemberKind {
  MEMBER_KIND_UNSPECIFIED = 0;
  MEMBER_KIND_HUMAN = 1;
  MEMBER_KIND_BOT = 2;
}

enum MemberStatus {
  MEMBER_STATUS_UNSPECIFIED = 0;
  MEMBER_STATUS_PENDING = 1;
  MEMBER_STATUS_ACTIVE = 2;
  MEMBER_STATUS_DEACTIVATED = 3;
  MEMBER_STATUS_GRADUATED = 4;
}

message Member {
  MemberCard card = 1;
  optional string email = 2;
  optional string channel_i_id = 3;
  repeated Role platform_roles = 4;
}

message MemberCard {
  string member_id = 1; // UUID
  string handle = 2;
  string display_name = 3;
  string avatar_url = 4;
  MemberKind kind = 5;
  MemberStatus status = 6;
  uint64 version = 7;
}
```

| Consumer | Reference | Local data and updates |
| --- | --- | --- |
| Tracker | Leads, project members, assignees, reviewers, creators, handoff participants and comment authors use member UUIDs. | Caches `MemberCard`. Reads a missing card with `BatchGetMembers`. Applies `member.created`, `member.updated` and `member.deactivated`. |
| Chat | Channel members and message authors use member UUIDs. | Uses the same card, lookup and events in its own cache. Older events cannot overwrite a newer card. |
| API Gateway | Uses the token subject and requests cards for authenticated lookups. | Caches verification keys. Consumes deactivation for access invalidation. |
| AI, MCP & Agents | Uses bot IDs and caller IDs in the audit log. | Gets task context through Tracker and exchanges PATs or bot credentials with Identity. Consumes deactivation for access invalidation. |

Identity increases the card version on each change. Tracker and Chat can catch up with `ListChangedMembers`.

## Message shapes

`forge-contracts` holds the versioned Protobuf definitions and the gateway's OpenAPI definition. Below, `?` means optional and `[]` means a list. Internal IDs are UUIDs. Task state, priority and type use the values in the [proposal](proposal.md#projects-and-tasks).

| Message | Fields |
| --- | --- |
| `Session` | `access_token, refresh_token, expires_at` |
| `AccessToken` | `access_token, expires_at, scopes[]` |
| `Project` | `project_id, key, name, description, github_repo, lead_member_id, status` |
| `Membership` | `project_id, member_id, role, active` |
| `Milestone` | `milestone_id, project_id, title, due_date` |
| `TaskSummary` | `task_id, key, title, state, priority, type, assignee_id?, reviewer_id?, due_date?, label_ids[], version` |
| `TaskDetail` | `task` (TaskSummary), `project_id, creator_id, description_md, acceptance_criteria_md, milestone_id?, estimate?, checklist[], blocks[], blocked_by[], needs_reassignment, assignee_card?, reviewer_card?, pull_request?` |
| `ChecklistItem` | `item_id, text, done, position` |
| `TaskMutation` | `task` (TaskDetail), `handoff?` (Handoff) |
| `Comment` | `comment_id, task_id, author_id, body_md, visibility, created_at, url` |
| `Handoff` | `handoff_id, task_id, by_member_id, from_member_id?, to_member_id, note, created_at` |
| `PullRequest` | `repo, number, url, head_sha, state, latest_ci?, review_summary?` |
| `ReviewContext` | `task_key, acceptance_criteria_md, pull_request` (PullRequest) |
| `TimelineEntry` | `entry_id, task_id, kind, actor_id?, occurred_at, source_url, correlation_id, details` |
| `InboxItem` | `inbox_item_id, task_id, kind, message, created_at, read_at?` |
| `ChannelSummary` | `channel_id, kind, title, project_id?, task_id?, unread_count` |
| `ChatMessage` | `message_id, channel_id, author_id, body_md, task_keys[], created_at, client_msg_id?` |
| `Presence` | `member_id, state` (online, offline or unknown in a composed response) |
| `AgentRun` | `run_id, kind, bot_member_id, project_id?, task_id?, status, started_at, finished_at?, correlation_id` |
| `ToolCall` | `sequence, name, target_id?, status, latency_ms, outcome_summary?` |

Tracker uses `source_url` for links to GitHub and Forge activity. It applies the same visibility to comments and their timeline entries.
