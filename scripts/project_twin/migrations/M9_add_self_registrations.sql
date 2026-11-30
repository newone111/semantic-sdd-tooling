-- SPEC 2.6 v23 TODO-14 — self-registration marketplace storage
--
-- Holds pending public signups and their verification tokens. A tenant is NOT
-- created at request time; it is created only when the email token verifies, so
-- unverified addresses cannot mass-provision tenants.
--
-- token_hash stores SHA-256 of the token; the plaintext exists only in the
-- outbound email, so a database read cannot be replayed into a verification.

CREATE TABLE IF NOT EXISTS project_twin.self_registrations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email VARCHAR(255) NOT NULL,
    email_normalized VARCHAR(255) NOT NULL,
    organization VARCHAR(255) NOT NULL,
    contact_name VARCHAR(255),
    token_hash VARCHAR(128) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING'
        CHECK (status IN ('PENDING', 'VERIFIED', 'EXPIRED', 'REJECTED')),
    tenant_id UUID REFERENCES project_twin.tenants(id) ON DELETE SET NULL,
    request_ip VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    verified_at TIMESTAMPTZ,
    expires_at TIMESTAMPTZ NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_self_registrations_token_hash
    ON project_twin.self_registrations(token_hash);
CREATE INDEX IF NOT EXISTS idx_self_registrations_email
    ON project_twin.self_registrations(email_normalized);
CREATE INDEX IF NOT EXISTS idx_self_registrations_ip_created
    ON project_twin.self_registrations(request_ip, created_at);
CREATE INDEX IF NOT EXISTS idx_self_registrations_status
    ON project_twin.self_registrations(status);
