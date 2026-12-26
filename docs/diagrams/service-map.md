# Service map

```mermaid
flowchart TB
    browser["React SPA"]
    mentor["Claude Code"]
    github["GitHub App and Actions"]
    edge["API Gateway · TypeScript"]
    identity["Identity · Kotlin"]
    tracker["Tracker · Python"]
    chat["Chat · Go"]
    agents["AI / MCP / Agents · TypeScript"]
    queue["RabbitMQ · forge.events"]

    browser -->|REST| edge
    browser <-->|WebSocket| chat
    mentor -->|MCP Streamable HTTP| edge
    github -->|Webhooks and review job requests| edge
    edge -->|gRPC| identity
    edge -->|gRPC| tracker
    edge -->|gRPC| chat
    edge -->|MCP forwarding and audit calls| agents

    tracker -->|Ready PR and dispatch Actions| github
    identity --> iddb[("identity_db")]
    tracker --> taskdb[("tracker_db")]
    chat --> chatdb[("chat_db")]
    agents --> logdb[("agentlog_db")]

    identity -.->|Member events| queue
    tracker -.->|Project and task events| queue
    edge -.->|Verified webhook events| queue
    queue -.-> tracker
    queue -.-> chat
    queue -.-> agents
    queue -.-> edge
```

Tracker and Chat use Identity gRPC for member cache misses and backfill. Chat calls Tracker for project and task access. AI calls Identity for scoped tokens, Tracker for task data and Chat to post standups. The [communication reference](../communication.md#grpc-calls) lists those calls. The outbound GitHub App call comes from Tracker's worker. GitHub Actions runs the PR review using GitHub Models.
