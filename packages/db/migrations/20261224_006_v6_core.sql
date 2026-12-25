-- TradeFlow v6 core. A fresh schema: the v5 migrations are gone, there was no production data.

CREATE TABLE companies (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL
);

CREATE TABLE users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id uuid NOT NULL REFERENCES companies (id),
    email text NOT NULL,
    password_hash text NOT NULL,
    role text NOT NULL DEFAULT 'operator' CHECK (role IN ('operator', 'admin')),
    failed_logins integer NOT NULL DEFAULT 0,
    locked_until timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX users_email_key ON users (lower(email));

CREATE TABLE sessions (
    token_hash text PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users (id),
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE batches (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id uuid NOT NULL REFERENCES companies (id),
    created_by uuid NOT NULL REFERENCES users (id),
    status text NOT NULL DEFAULT 'extracting' CHECK (status IN
        ('extracting', 'needs_review', 'approved', 'submitting', 'accepted', 'rejected', 'failed')),
    version integer NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX batches_company_idx ON batches (company_id, created_at DESC);

CREATE TABLE documents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    batch_id uuid NOT NULL REFERENCES batches (id),
    doc_type text NOT NULL CHECK (doc_type IN ('bill_of_lading', 'packing_list', 'invoice')),
    filename text NOT NULL,
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    mime text NOT NULL,
    size bigint NOT NULL CHECK (size > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (batch_id, sha256),
    UNIQUE (batch_id, doc_type)
);

CREATE TABLE fields (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id uuid NOT NULL REFERENCES documents (id),
    batch_id uuid NOT NULL REFERENCES batches (id),
    key text NOT NULL,
    value jsonb,
    page integer,
    status text NOT NULL CHECK (status IN ('ok', 'needs_check', 'confirmed', 'edited')),
    reason text,
    source text NOT NULL CHECK (source IN ('text_layer', 'image', 'person')),
    raw jsonb,
    updated_by uuid REFERENCES users (id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (document_id, key)
);
CREATE INDEX fields_batch_idx ON fields (batch_id);

CREATE TABLE reviews (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    batch_id uuid NOT NULL REFERENCES batches (id),
    version integer NOT NULL,
    approved_by uuid NOT NULL REFERENCES users (id),
    approved_at timestamptz NOT NULL DEFAULT now(),
    data jsonb NOT NULL,
    data_sha256 text NOT NULL,
    cancelled_at timestamptz
);
CREATE UNIQUE INDEX reviews_one_valid_per_batch ON reviews (batch_id) WHERE cancelled_at IS NULL;

CREATE TABLE submissions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    review_id uuid NOT NULL UNIQUE REFERENCES reviews (id),
    batch_id uuid NOT NULL REFERENCES batches (id),
    aju text NOT NULL UNIQUE,
    status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'accepted', 'rejected', 'failed')),
    payload jsonb NOT NULL,
    reason text,
    response jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX submissions_batch_idx ON submissions (batch_id);

CREATE TABLE jobs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    kind text NOT NULL,
    payload jsonb NOT NULL,
    unique_key text NOT NULL UNIQUE,
    status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'dead')),
    attempts integer NOT NULL DEFAULT 0,
    run_at timestamptz NOT NULL DEFAULT now(),
    locked_by text,
    locked_until timestamptz,
    last_error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX jobs_open_idx ON jobs (run_at) WHERE status IN ('queued', 'running');

CREATE TABLE audit_log (
    id bigserial PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    batch_id uuid REFERENCES batches (id),
    user_id uuid REFERENCES users (id),
    actor text NOT NULL,
    action text NOT NULL,
    before jsonb,
    after jsonb,
    at timestamptz NOT NULL,
    prev_hash text NOT NULL UNIQUE,  -- unique: two rows can never follow the same row
    hash text NOT NULL
);
CREATE INDEX audit_log_company_idx ON audit_log (company_id, id);
CREATE INDEX audit_log_batch_idx ON audit_log (batch_id, id);
