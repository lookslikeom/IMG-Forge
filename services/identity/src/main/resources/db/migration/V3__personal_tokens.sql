-- Store only credential digests and the platform-wide Admin grant in Identity.
CREATE TABLE role_grant (
    member_id UUID REFERENCES members(id),
    role TEXT CHECK (role = 'ADMIN'),
    granted_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (member_id, role)
);

CREATE TABLE personal_access_token (
    id UUID PRIMARY KEY,
    member_id UUID NOT NULL REFERENCES members(id),
    name VARCHAR(100) NOT NULL,
    token_hash BYTEA NOT NULL UNIQUE,
    scopes TEXT[] NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ
);
