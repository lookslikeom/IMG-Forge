# Tracker database

Tables for projects and tasks use local foreign keys. Member IDs come from Identity. Tracker displays profile data from its cache.

## Projects and work

```mermaid
erDiagram
    PROJECT ||--o{ PROJECT_MEMBERSHIP : grants
    PROJECT ||..o{ MILESTONE : schedules
    PROJECT ||..o{ TASK : contains
    PROJECT ||..o{ LABEL : defines
    MILESTONE o|..o{ TASK : groups
    TASK ||--o{ TASK_LABEL : carries
    LABEL ||--o{ TASK_LABEL : marks
    TASK ||--o{ TASK_DEPENDENCY : blocks
    TASK ||--o{ TASK_DEPENDENCY : is_blocked_by
    TASK ||..o{ CHECKLIST_ITEM : has

    PROJECT {
        uuid id PK
        string key UK
        string name
        string description
        string github_repo
        uuid lead_member_id "Identity"
        string status
        int next_task_number
    }
    PROJECT_MEMBERSHIP {
        uuid project_id PK, FK
        uuid member_id PK "Identity"
        string role PK "Mentor or Developer"
        boolean active
    }
    MILESTONE {
        uuid id PK
        uuid project_id FK
        string title
        date due_date
    }
    TASK {
        uuid id PK
        uuid project_id FK
        uuid milestone_id FK "Optional"
        int number "Unique within project"
        string title
        text description_md
        text acceptance_criteria_md
        string state
        string priority
        string type
        uuid assignee_id "Identity, optional"
        uuid reviewer_id "Identity, optional"
        uuid creator_id "Identity"
        date due_date "Optional"
        decimal estimate "Optional"
        string rank
        bigint version
        boolean needs_reassignment
    }
    LABEL {
        uuid id PK
        uuid project_id FK
        string name
    }
    TASK_LABEL {
        uuid task_id PK, FK
        uuid label_id PK, FK
    }
    TASK_DEPENDENCY {
        uuid blocker_id PK, FK
        uuid blocked_id PK, FK
    }
    CHECKLIST_ITEM {
        uuid id PK
        uuid task_id FK
        string text
        boolean done
        int position
    }
```

## Task history

```mermaid
erDiagram
    TASK ||..o{ COMMENT : has
    TASK ||..o{ HANDOFF : passes_through
    TASK ||..o{ TIMELINE_ENTRY : records
    TASK ||..o{ INBOX_ITEM : sends_notices
    TASK ||..o| PULL_REQUEST_LINK : links_current_pr
    PULL_REQUEST_LINK o|..o{ TIMELINE_ENTRY : provides_evidence

    COMMENT {
        uuid id PK
        uuid task_id FK
        uuid author_id "Identity"
        text body_md
        string visibility
        timestamp created_at
    }
    HANDOFF {
        uuid id PK
        uuid task_id FK
        uuid by_member_id "Identity"
        uuid from_member_id "Identity, optional"
        uuid to_member_id "Identity"
        string note
        timestamp created_at
    }
    TIMELINE_ENTRY {
        uuid id PK
        uuid task_id FK
        uuid pr_link_id FK "Optional"
        uuid actor_id "Identity, optional"
        string kind
        string visibility
        string source_url
        jsonb details
        string correlation_id
        timestamp occurred_at
    }
    INBOX_ITEM {
        uuid id PK
        uuid task_id FK
        uuid member_id "Identity"
        string kind
        string message
        timestamp created_at
        timestamp read_at "Optional"
    }
    PULL_REQUEST_LINK {
        uuid id PK
        uuid task_id FK, UK
        string repo
        int pr_number
        string url
        string head_sha
        string state
    }
```

`member_cache` uses `member_id` as its local primary key and stores the fields from `MemberCard`. `outbox` and `processed_event` track publication and consumed deliveries. A timeline entry can retain the PR URL and head SHA at the time of the event, even after the current PR changes.
