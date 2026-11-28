# Database design

An `FK` connects tables in the same database. A field marked with a service name points to an ID owned by that service.

| Database | Owner | Diagram |
| --- | --- | --- |
| `identity_db` | Identity | [Members, roles and credentials](diagrams/identity-er.md) |
| `tracker_db` | Tracker | [Projects, tasks and their history](diagrams/tracker-er.md) |
| `chat_db` | Chat | [Channels, messages and read markers](diagrams/chat-er.md) |
| `agentlog_db` | AI, MCP & Agents | [Agent runs and MCP calls](diagrams/agent-log-er.md) |

Tracker and Chat store a small [MemberCard](contracts.md#member-comes-first) cache. Identity owns the member table. The AI service stores audit data only.

## Tracker rules

- Tracker allocates task numbers from a project counter. A unique `(project_id, number)` pair gives each task a key like `CHK-142`.
- Project membership uses `(project_id, member_id, role)` so one member can hold both project roles. Milestones, labels and dependency pairs stay inside the task's project. A task cannot depend on itself.
- Tracker writes the new assignee, handoff note, timeline entry and inbox notice together.
- Repo and PR number identify a linked PR. CI and review entries include a commit SHA and source link. Internal comment activity uses the comment's visibility.

## Chat rules

Each project and task gets one channel. A direct channel is unique to its two member IDs. A read marker points to a message in the same channel, and the client message ID lets Chat recognize a resend by the same author.

## Queue and audit tables

Identity and Tracker keep unpublished events in an outbox. Consumers that write to their database record processed event IDs. The audit log keeps agent runs, tool calls, outcomes and correlation IDs.
