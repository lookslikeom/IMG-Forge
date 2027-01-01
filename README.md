# IMG Forge

**Local setup and mentor demo** — [Run the core services and MCP](docs/core-services.md) · [Open the MCP setup page](services/ai/setup.html)

IMG Forge is a project tracker for IMG. A mentor hands off a task with a note and follows its progress on the project board. The developer can ask questions in the task thread and link a pull request using the task key.

The task timeline brings handoffs, CI results and review notes together. A mentor can see what’s waiting on them and approve the task from Forge. Mentors can also look up and update tasks from Claude Code through MCP.

## Tech stack

- **Frontend.** React and TypeScript.
- **Backend.** Kotlin and Spring Boot for Identity, Python and Django for Tracker, Go for Chat, and TypeScript with Node.js for AI/MCP and the Fastify gateway.
- **Data and communication.** PostgreSQL per service, gRPC with Protobuf, RabbitMQ for events, and WebSockets for chat.
- **Planned reviews and deployment.** GitHub Actions will run CI and call a configurable review provider. Docker Compose will bring up the full stack.

| Start here | What it covers |
| --- | --- |
| [Proposal](docs/proposal.md) | MVP features and what I’ll build at each checkpoint |
| [Architecture](docs/architecture.md) | Service boundaries, data ownership, and permissions |
| [Service map](docs/diagrams/service-map.md) | How the browser, GitHub and the backend services connect |
| [Data model](docs/data-model.md) | Database ownership, constraints, and four ER diagrams |
| [Shared contracts](docs/contracts.md) | Member and MemberCard, their consumers, and shared message shapes |
| [Service communication](docs/communication.md) | gRPC calls, RabbitMQ events, WebSockets, and the GitHub review flow |
| [MCP and agents](docs/mcp.md) | Tool inputs and outputs, token scopes, setup, and agent permissions |
| [Wireframes](docs/wireframes.md) | Board, task page, chat panel, and review timeline |

## Reading the backend code

The Gateway accepts HTTP requests and forwards them to Tracker over gRPC. Tracker verifies the caller’s token, checks project permissions and reads or writes tasks. Identity owns member profiles and signing keys.

| File | What to look for |
| --- | --- |
| [Gateway routes](services/gateway/src/tracker_routes.ts) | How an HTTP method, URL and request body select a Tracker operation |
| [Tracker client](services/gateway/src/tracker_client.ts) | How the Gateway sends the request, token and request ID to Tracker |
| [Tracker task service](services/tracker/tracker/task_service.py) | How both HTTP and gRPC handlers share task operations and workflow rules |
| [Identity profile service](services/identity/src/main/kotlin/forge/identity/ProfileService.kt) | How a profile change and its outgoing event commit together |
| [Tracker member consumer](services/tracker/tracker/management/commands/consume_member_events.py) | How Tracker saves a profile update before acknowledging the message |

### Gateway configuration

These JSON files use a format that excludes comments.

- [package.json](services/gateway/package.json) lists the dependencies and commands for generating types, building and starting the Gateway.
- [package-lock.json](services/gateway/package-lock.json) records the exact dependency versions npm installs. npm regenerates it when dependencies change.
- [tsconfig.json](services/gateway/tsconfig.json) tells TypeScript how to check the source in `src/` and compile it into JavaScript in `dist/`.

### MCP service

- [server.ts](services/ai/src/server.ts) authenticates each request and starts the Streamable HTTP transport.
- [tools.ts](services/ai/src/tools.ts) defines tool inputs, checks scopes and returns results to the assistant.
- [clients.ts](services/ai/src/clients.ts) exchanges the personal token with Identity and calls Tracker over gRPC.
- [audit.ts](services/ai/src/audit.ts) records each call in the separate audit database.
- [package.json](services/ai/package.json), [package-lock.json](services/ai/package-lock.json) and [tsconfig.json](services/ai/tsconfig.json) define the build, exact dependency versions and compiler settings.

### Example data

The `seed_tracker` and `seed-members` commands create sample records for demonstrations. The task APIs look up the project and task supplied by the caller. The `demo_member_event` command uses a sample card in a temporary queue.

## GitHub review

The draft-PR → CI → Gemini advisory review → Forge timeline pipeline is implemented. See [GitHub review setup and verification](docs/github-review.md) for the protected environment, App subscriptions, migration and demo. A mentor remains responsible for approval.
