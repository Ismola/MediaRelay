CREATE TABLE IF NOT EXISTS accounts (
    id uuid PRIMARY KEY,
    email text NOT NULL UNIQUE,
    password text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS sessions (
    token text PRIMARY KEY,
    account_id uuid NOT NULL REFERENCES accounts ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS devices (
    id text PRIMARY KEY,
    account_id uuid NOT NULL REFERENCES accounts ON DELETE CASCADE,
    name text NOT NULL,
    token text NOT NULL UNIQUE,
    revoked boolean NOT NULL DEFAULT false,
    revision integer NOT NULL DEFAULT 0,
    desired jsonb,
    reported jsonb,
    conflict boolean NOT NULL DEFAULT false,
    last_seen timestamptz
);
CREATE INDEX IF NOT EXISTS devices_by_owner ON devices(account_id);
CREATE TABLE IF NOT EXISTS pairings (
    proof text PRIMARY KEY,
    device_id text NOT NULL,
    name text NOT NULL,
    code text NOT NULL UNIQUE,
    expires_at timestamptz NOT NULL,
    approved boolean NOT NULL DEFAULT false
);
CREATE TABLE IF NOT EXISTS commands (
    id uuid PRIMARY KEY,
    device_id text NOT NULL REFERENCES devices ON DELETE CASCADE,
    action text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    completed_at timestamptz
);
CREATE INDEX IF NOT EXISTS commands_by_device ON commands(device_id, expires_at);
CREATE TABLE IF NOT EXISTS audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id uuid NOT NULL REFERENCES accounts ON DELETE CASCADE,
    device_id text,
    event text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS audit_by_owner ON audit(account_id, id DESC);
CREATE TABLE IF NOT EXISTS request_limits (
    key text PRIMARY KEY,
    bucket bigint NOT NULL,
    attempts integer NOT NULL
);
