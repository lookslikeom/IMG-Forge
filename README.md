# IMG Forge

IMG Forge is a project tracker for IMG. A mentor hands off a task with a note and follows its progress on the project board. The developer can ask questions in the task thread and link a pull request using the task key.

The task timeline brings the handoff, CI results, and Claude’s review notes together. A mentor can see what’s waiting on them and approve the task from Forge. Mentors can also look up and update tasks from Claude Code through MCP.

## Tech stack

- **Frontend.** React and TypeScript.
- **Backend.** Kotlin and Spring Boot for Identity, Python and Django for Tracker, Go for Chat, and TypeScript with Node.js for AI/MCP and the Fastify gateway.
- **Data and communication.** PostgreSQL per service, gRPC with Protobuf, RabbitMQ for events, and WebSockets for chat.
- **Reviews and local setup.** GitHub Actions runs CI and Claude reviews. Docker Compose brings up the services locally.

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
