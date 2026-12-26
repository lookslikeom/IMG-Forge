# IMG Forge proposal

I want a mentor to be able to open a task and see who's working on it and whether it's ready to review. In the wireframes, Ronit hands off timetable bug **CHK-142** to Om. Om links a PR and moves the task to **In Review**. Ronit can check the CI result and the AI review notes on the task before approving it.

Identity uses Kotlin and Spring Boot 4.2.1. Tracker uses Python, Django 5.2 views for HTTP requests and grpcio for calls between services. The [architecture guide](architecture.md) describes the service boundaries.

## MVP features

### Sign-in and access

- Sign in with Channel i (Omniport OAuth 2.0), or sign up with email and password and verify your address with an OTP.
- Identity issues a signed internal token. Each service verifies it and checks permissions on the resource being accessed.
- Admin applies across Forge. Mentor and Developer apply per project. A member can hold all three roles.

### Projects and tasks

- A project has a short key, a description, a linked GitHub repository, a lead, and an Active or Archived status. A project can have multiple mentors and developers. Milestones group tasks and have due dates.
- The project sidebar opens Board, List, Members and Milestones. Drag cards between columns on the board. Board, List and My Tasks filter by state, priority, assignee, label and due date.
- Each task has a key such as `CHK-142`, a title, description, acceptance criteria, priority, type, labels, assignee, reviewer, due date, estimate, a checklist, and dependencies in both directions.
- The workflow states are Backlog, Todo, In Progress, In Review, Blocked, Done and Cancelled. Priorities are Urgent, High, Medium and Low. Types are Feature, Bug, Chore and Docs.
- A mentor or admin assigns work with a handoff note. Forge records the handoff and puts a notice in the developer's inbox. Task comments support Markdown, @mentions, and public or internal visibility. The timeline records each task change and links to its source.

### Chat

- Chat provides one room per project, one thread per task, and direct messages. Messages, typing, presence and unread counts update over WebSockets.
- It displays author names and avatars from its local Identity cache. Members can @mention one another, and a key such as `CHK-142` becomes a task link.

### GitHub review

- The task key in the PR title or branch links it to Forge. On submission, the GitHub App marks the linked draft PR ready.
- GitHub Actions runs tests, lint and build. The review job uses GitHub Models to check the diff against the task's acceptance criteria and post inline comments and a summary. Webhooks bring the results and links back to the timeline.
- The review job reads the model endpoint and model name from environment variables and the API key from GitHub Actions secrets. This lets us switch providers while keeping the review workflow and task timeline intact.
- A mentor approves in Forge to move the task to Done and can request PR approval through the App. People decide when to approve and merge.

### MCP and agents

- A mentor or admin can use Claude Code to find and manage tasks through a remote MCP server. Personal access tokens have scopes, expire and can be revoked. The settings page gives the mentor the connection command and config.
- Four scoped bot Members handle triage, PR review, morning standups and nudges. The triage bot suggests a type, priority and labels in an internal comment. People choose assignees. Forge logs every agent run and tool call.

## Build order

- **8 December.** Get Identity, Tracker and the gateway talking over gRPC and events. Use the shared Member contract and get a mentor reading and updating tasks through MCP before building the UI.
- **28 December.** Build Chat and the frontend. Run the GitHub App and Actions review flow and show its results on the task timeline.
- **5 January.** Start everything with Docker Compose and seed sample members, projects, tasks and chat history. Demo a task from handoff to approval, the agents, a mentor creating, handing off and commenting through MCP, and cached member displays in Tracker and Chat while Identity is stopped.
