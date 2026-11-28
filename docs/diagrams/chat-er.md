# Chat database

Channels can be project rooms, task threads or direct messages. Chat keeps a local display card for each author it knows.

```mermaid
erDiagram
    CHANNEL ||--o{ CHANNEL_MEMBER : includes
    CHANNEL ||..o{ MESSAGE : stores
    MESSAGE o|..o{ CHANNEL_MEMBER : marks_last_read

    CHANNEL {
        uuid id PK
        string kind
        string title
        uuid project_id "Tracker, optional"
        uuid task_id "Tracker, optional"
        string dm_key UK "Optional"
        timestamp archived_at "Optional"
    }
    CHANNEL_MEMBER {
        uuid channel_id PK, FK
        uuid member_id PK "Identity"
        uuid last_read_message_id FK "Optional"
    }
    MESSAGE {
        uuid id PK
        uuid channel_id FK
        uuid author_id "Identity"
        text body_md
        string client_msg_id
        timestamp created_at
    }
    MEMBER_CACHE {
        uuid member_id PK "Identity"
        string handle
        string display_name
        string avatar_url
        string kind
        string status
        bigint version
    }
    PROCESSED_EVENT {
        uuid event_id PK
        timestamp processed_at
    }
```

The display cache has no FK to Identity. `processed_event` helps Chat apply incoming events once. Presence and typing are connection state in memory.
