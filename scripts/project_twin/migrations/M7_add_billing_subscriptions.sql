-- SPEC 2.6 v23 TODO-12 — Billing / Subscription schema
--
-- Adds subscription state that authorization gates read before granting
-- tenant- or workspace-scoped access. One subscription row per tenant
-- (the billing entity is the tenant, not the individual user).
--
-- Design notes:
--   * plan_tier is a closed set so feature gates can switch on it safely.
--   * status mirrors the states the gate must distinguish: an ACTIVE
--     subscription grants full access, PAST_DUE/TRIALING grant read-only
--     during a grace window, and CANCELED/EXPIRED/UNPAID deny.
--   * grace_period_ends_at drives the read-only grace window; NULL means no
--     grace window is in effect.

CREATE TABLE IF NOT EXISTS project_twin.subscriptions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL UNIQUE REFERENCES project_twin.tenants(id) ON DELETE CASCADE,
    plan_tier VARCHAR(30) NOT NULL DEFAULT 'FREE'
        CHECK (plan_tier IN ('FREE', 'STANDARD', 'PRO', 'ENTERPRISE')),
    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE'
        CHECK (status IN ('ACTIVE', 'TRIALING', 'PAST_DUE', 'CANCELED', 'EXPIRED', 'UNPAID')),
    current_period_start TIMESTAMPTZ,
    current_period_end TIMESTAMPTZ,
    grace_period_ends_at TIMESTAMPTZ,
    external_subscription_id VARCHAR(255),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_subscriptions_tenant ON project_twin.subscriptions(tenant_id);
CREATE INDEX IF NOT EXISTS idx_subscriptions_status ON project_twin.subscriptions(status);

-- Every existing tenant gets an ACTIVE STANDARD subscription so this migration
-- does not retroactively lock out tenants that predate billing. Tenants that
-- should be restricted are set explicitly by an operator.
INSERT INTO project_twin.subscriptions (tenant_id, plan_tier, status, current_period_start, current_period_end)
SELECT t.id, 'STANDARD', 'ACTIVE', NOW(), NOW() + INTERVAL '100 years'
FROM project_twin.tenants t
ON CONFLICT (tenant_id) DO NOTHING;

-- Feature entitlement matrix (which plan unlocks which feature key). Kept as a
-- table rather than code so entitlement changes do not require a deploy.
CREATE TABLE IF NOT EXISTS project_twin.plan_features (
    plan_tier VARCHAR(30) NOT NULL
        CHECK (plan_tier IN ('FREE', 'STANDARD', 'PRO', 'ENTERPRISE')),
    feature_key VARCHAR(100) NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    PRIMARY KEY (plan_tier, feature_key)
);

INSERT INTO project_twin.plan_features (plan_tier, feature_key, enabled) VALUES
    ('FREE',       'workspace.create',       FALSE),
    ('FREE',       'workspace.member.add',   FALSE),
    ('FREE',       'scim.provisioning',      FALSE),
    ('FREE',       'abac.policies',          FALSE),
    ('STANDARD',   'workspace.create',       TRUE),
    ('STANDARD',   'workspace.member.add',   TRUE),
    ('STANDARD',   'scim.provisioning',      FALSE),
    ('STANDARD',   'abac.policies',          FALSE),
    ('PRO',        'workspace.create',       TRUE),
    ('PRO',        'workspace.member.add',   TRUE),
    ('PRO',        'scim.provisioning',      TRUE),
    ('PRO',        'abac.policies',          TRUE),
    ('ENTERPRISE', 'workspace.create',       TRUE),
    ('ENTERPRISE', 'workspace.member.add',   TRUE),
    ('ENTERPRISE', 'scim.provisioning',      TRUE),
    ('ENTERPRISE', 'abac.policies',          TRUE)
ON CONFLICT (plan_tier, feature_key) DO UPDATE SET enabled = EXCLUDED.enabled;
