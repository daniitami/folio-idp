CREATE TABLE IF NOT EXISTS integrations (
    id text PRIMARY KEY,
    name text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('webhook','simulator','api')),
    scope text NOT NULL CHECK (scope IN ('invoice','contract','receipt','all')),
    automatic boolean NOT NULL DEFAULT false,
    enabled boolean NOT NULL DEFAULT false,
    revision integer NOT NULL DEFAULT 1,
    host text,
    endpoint bytea,
    credential bytea,
    key_digest bytea UNIQUE,
    created timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS integration_mappings (
    integration_id text REFERENCES integrations ON DELETE CASCADE,
    source text NOT NULL,
    target text NOT NULL,
    PRIMARY KEY (integration_id, source),
    UNIQUE (integration_id, target)
);

CREATE TABLE IF NOT EXISTS integration_jobs (
    id text PRIMARY KEY,
    integration_id text NOT NULL REFERENCES integrations ON DELETE CASCADE,
    document_id text NOT NULL REFERENCES documents ON DELETE CASCADE,
    version integer NOT NULL,
    revision integer NOT NULL,
    status text NOT NULL DEFAULT 'Pending' CHECK (status IN
        ('Pending','Processing','Successful','Failed','Retry scheduled','Requires review','Cancelled')),
    attempts integer NOT NULL DEFAULT 0,
    next_attempt timestamptz NOT NULL DEFAULT now(),
    created timestamptz NOT NULL DEFAULT now(),
    updated timestamptz NOT NULL DEFAULT now(),
    message text NOT NULL DEFAULT 'Queued',
    UNIQUE (integration_id, document_id, version)
);
CREATE INDEX IF NOT EXISTS integration_jobs_due ON integration_jobs(next_attempt)
    WHERE status IN ('Pending','Retry scheduled');

CREATE TABLE IF NOT EXISTS integration_logs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    integration_id text NOT NULL REFERENCES integrations ON DELETE CASCADE,
    job_id text REFERENCES integration_jobs ON DELETE CASCADE,
    occurred_at timestamptz NOT NULL DEFAULT now(),
    message text NOT NULL
);

CREATE TABLE IF NOT EXISTS external_records (
    integration_id text REFERENCES integrations ON DELETE CASCADE,
    document_id text REFERENCES documents ON DELETE CASCADE,
    version integer NOT NULL,
    remote_id bytea,
    delivered_at timestamptz NOT NULL DEFAULT now(),
    needs_review boolean NOT NULL DEFAULT false,
    PRIMARY KEY (integration_id, document_id)
);
