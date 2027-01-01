# Service boundaries

| Service | Stack | Responsibility |
| --- | --- | --- |
| Identity | Kotlin, Spring Boot 4.2.1 and Spring Security | Owns Member and Role, signs tokens and publishes member changes. |
| Tracker | Python, Django 5.2 views and grpcio | Owns projects, memberships, milestones, tasks, handoffs, comments, inbox notices and task history. |
| Chat | Go, grpc-go and WebSockets | Owns channels, messages and read markers. Keeps presence and typing in memory. |
| AI, MCP & Agents | TypeScript, Node.js 22 LTS | Hosts MCP with the TypeScript SDK and records agent and tool calls. GitHub Actions runs PR reviews using the Gemini API. |
| API Gateway | TypeScript and Fastify | Handles Channel i OAuth, browser requests, MCP routing and GitHub webhooks. |
| Frontend | React and TypeScript | An SPA for projects, tasks and chat with keyboard navigation. |

Each core service has its own codebase, PostgreSQL database and database credentials. Services generate bindings for their language from `forge-contracts`. The gateway is stateless. See the [service map](diagrams/service-map.md).

## Who can do what

Identity owns the `Role` enum and the platform Admin grant. Tracker stores Mentor and Developer on project memberships and checks those memberships when handling a request.

| Action | Developer on the project | Mentor on the project | Admin |
| --- | --- | --- | --- |
| View project work and public comments | Yes | Yes | Yes |
| Move assigned work, comment publicly, submit for review | Own tasks | Yes | Yes |
| Read and write internal comments | No | Yes | Yes |
| Create tasks, edit task details and hand off work | No | Yes | Yes |
| Approve review or cancel a task | No | Yes | Yes |
| Use MCP | No | Own projects | All projects |
| Manage projects, members and role grants | No | No | Yes |

The gateway sends the verified Channel i profile to Identity. Identity also handles email sign-in and issues a signed JWT with the member ID and platform roles. Services verify it with cached public keys. Tracker checks project and task permissions. Chat uses Tracker for project and task access and checks direct message membership locally.

## What happens when a member changes

- **Rename.** `member.updated` refreshes the cached name in Tracker and Chat. Task and message rows keep the same member ID.
- **Graduation or deactivation.** Identity revokes credentials and sends `member.deactivated`. Tracker flags open assignments and pending reviews. Chat clears presence and keeps old messages readable. Token verifiers revoke outstanding access when they get the event.
- **Identity outage.** Members with valid tokens can still see cached names and avatars. Signing in, refreshing a token and looking up uncached members need Identity.

## How a task page comes together

The gateway asks Tracker for the task and its cached assignee and reviewer cards. If Tracker allows the read, the gateway gets their presence from Chat and adds it to the response. If Chat times out, the page shows presence as unknown.
