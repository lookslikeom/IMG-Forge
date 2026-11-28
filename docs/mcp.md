# MCP tools and agents

Mentors and admins connect Claude Code to `/mcp` over Streamable HTTP. They create an expiring, revocable PAT in Forge settings and see the secret once. Identity stores the token hash. AI exchanges the PAT with Identity, and Tracker checks scope and project permissions on each call.

## Tool inputs and outputs

A question mark marks an optional input. The message types are in [Shared contracts](contracts.md#message-shapes).

| Tool | Scope | Inputs | Output |
| --- | --- | --- | --- |
| `list_projects` | `tasks:read` | `cursor?` | `{projects[{key, name, status}], next_cursor?}` for projects the caller can manage |
| `list_tasks` | `tasks:read` | `project_key, state?, assignee_id?, label_id?, cursor?` | `{tasks[TaskSummary], next_cursor?}` |
| `my_tasks` | `tasks:read` | `project_key?, state?, cursor?` | `{tasks[TaskSummary], next_cursor?}` for the caller's assignments |
| `get_task` | `tasks:read` | `task_key` | `{task: TaskDetail, comments[], timeline[], pull_request?}` |
| `search` | `tasks:read` | `query, project_key?, cursor?` | `{matches[{task_key, title, snippet}], next_cursor?}` |
| `create_task` | `tasks:write` | `project_key, title, description_md?, acceptance_criteria_md?, type?, priority?, due_date?, label_ids[]?` | `{task_key, url}` |
| `update_task` | `tasks:write` | `task_key, state?, priority?, assignee_id?, label_ids[]?, handoff_note?, expected_version?` | `{task: TaskDetail, handoff_id?}` |
| `add_comment` | `tasks:write` | `task_key, body_md, visibility` (public or internal) | `{comment_id, url}` |
| `handoff` | `tasks:write` | `task_key, assignee_id, note` | `{task_key, assignee_id, handoff_id}` |

`update_task` requires a handoff note when changing the assignee. The `review_task(task_id)` prompt returns the task, criteria and PR context with `tasks:read` access.

## Setup page

Forge fills the host and the new token into the command and snippet when the PAT is created.

```bash
claude mcp add --transport http forge https://forge.example/mcp \
  --header "Authorization: Bearer YOUR_PAT"
```

```json
{
  "mcpServers": {
    "forge": {
      "type": "http",
      "url": "https://forge.example/mcp",
      "headers": { "Authorization": "Bearer YOUR_PAT" }
    }
  }
}
```

## Bot permissions

| Agent | Trigger | What its scoped bot can do |
| --- | --- | --- |
| Triage | `task.created` | Read the task and add an internal comment suggesting its type, priority and labels. |
| Review | GitHub Actions after CI | Read the task's criteria and PR diff. Write inline comments and a review summary. |
| Standup | Each morning | Read recent activity for the project and post what changed and what is blocked to its room. |
| Nudge | Scheduled | Read stale, overdue or blocked tasks and send the assignee a notice in Forge with a suggested next step. |

Each agent acts as a bot Member with a scoped token. Forge logs every agent run and tool call.
