-- SPEC 2.6 v23 TODO-13 — ABAC policy storage
--
-- Attribute-Based Access Control policies. Each policy is a rule with a
-- condition tree evaluated against request context (subject attributes,
-- resource attributes, action, environment).
--
-- The condition tree is stored as JSONB:
--   { op: 'and'|'or'|'not', children: [...] }
--   { attr: 'subject.role', op: 'equals'|'in'|'contains'|'startsWith', value: ... }
--
-- effect = 'deny' wins over 'allow' regardless of specificity (deny-overrides
-- combining algorithm), matching the engine in api/services/abacPolicyEngine.js.

CREATE TABLE IF NOT EXISTS project_twin.abac_policies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID REFERENCES project_twin.tenants(id) ON DELETE CASCADE,
    name VARCHAR(200) NOT NULL,
    description TEXT,
    effect VARCHAR(10) NOT NULL DEFAULT 'allow' CHECK (effect IN ('allow', 'deny')),
    priority INTEGER NOT NULL DEFAULT 100,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    -- Null resource/action means "applies to all".
    resource_type VARCHAR(100),
    action VARCHAR(100),
    condition JSONB NOT NULL,
    created_by UUID REFERENCES project_twin.users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_abac_policies_tenant ON project_twin.abac_policies(tenant_id);
CREATE INDEX IF NOT EXISTS idx_abac_policies_enabled ON project_twin.abac_policies(enabled);
CREATE INDEX IF NOT EXISTS idx_abac_policies_resource_action
    ON project_twin.abac_policies(resource_type, action);

-- A tenant with no policies must not be silently wide-open once ABAC is
-- enabled for it; the engine's "no policy matched" behaviour is explicit
-- (NOT_APPLICABLE) rather than an implicit allow, so this table starts empty.
