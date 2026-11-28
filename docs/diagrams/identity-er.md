# Identity database

Identity owns all member records and the global Admin grant. One member can authenticate through Channel i or have an optional local password credential. An agent uses a bot credential tied to its own Member.

## Accounts and sign-in

```mermaid
erDiagram
    MEMBER ||--o| PASSWORD_CREDENTIAL : verifies_with
    MEMBER ||..o{ EMAIL_OTP : has_verification_codes
    MEMBER ||..o{ SESSION : signs_in_with

    MEMBER {
        uuid id PK
        string handle UK
        string display_name
        string email UK "Optional"
        string channel_i_id UK "Optional"
        string avatar_url
        string kind
        string status
        bigint version
        timestamp updated_at
    }
    PASSWORD_CREDENTIAL {
        uuid member_id PK, FK
        string password_hash
        timestamp email_verified_at "Optional until verified"
    }
    EMAIL_OTP {
        uuid id PK
        uuid member_id FK
        string code_hash
        timestamp expires_at
        timestamp used_at "Optional"
    }
    SESSION {
        uuid id PK
        uuid member_id FK
        string refresh_hash UK
        timestamp expires_at
        timestamp revoked_at "Optional"
    }
```

## Grants and credentials

```mermaid
erDiagram
    MEMBER ||--o{ ROLE_GRANT : holds
    MEMBER ||..o{ PERSONAL_ACCESS_TOKEN : creates
    MEMBER ||--o| BOT_CREDENTIAL : authenticates_as_bot

    ROLE_GRANT {
        uuid member_id PK, FK
        string role PK "Platform Admin"
        timestamp granted_at
    }
    PERSONAL_ACCESS_TOKEN {
        uuid id PK
        uuid member_id FK
        string name
        string token_hash UK
        string scopes
        timestamp expires_at
        timestamp revoked_at "Optional"
    }
    BOT_CREDENTIAL {
        uuid member_id PK, FK
        string secret_hash
        string allowed_scopes
    }
```

`signing_key` stores the key ID, public key and protected private key material. `outbox` stores the event ID, envelope and publish timestamp. They are standalone tables in `identity_db`.
