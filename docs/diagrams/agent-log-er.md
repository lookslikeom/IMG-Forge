# Agent and MCP log database

The agent log records what a run did and lets a reviewer follow its tool calls. A mentor's MCP call has its own record.

```mermaid
erDiagram
    AGENT_RUN ||..o{ AGENT_TOOL_CALL : records

    AGENT_RUN {
        uuid id PK
        uuid bot_member_id "Identity"
        uuid project_id "Tracker, optional"
        uuid task_id "Tracker, optional"
        string kind
        string trigger
        string status
        string correlation_id
        timestamp started_at
        timestamp finished_at "Optional"
    }
    AGENT_TOOL_CALL {
        uuid id PK
        uuid run_id FK
        int sequence "Unique within run"
        string name
        string target_id "External reference"
        string result
        int latency_ms
        timestamp recorded_at
    }
    MCP_CALL {
        uuid id PK
        uuid caller_id "Identity"
        string tool
        string result
        string correlation_id
        timestamp recorded_at
    }
```

The caller and target IDs point to records owned outside this database. The log stores outcomes and trace details.
