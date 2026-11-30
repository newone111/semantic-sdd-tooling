-- SPEC 2.6 v23 TODO-12 — rollback for M7_add_billing_subscriptions.sql
-- Drops the billing tables. Subscription state is re-derivable from the
-- billing provider, so this rollback is safe to run.

DROP TABLE IF EXISTS project_twin.plan_features;
DROP TABLE IF EXISTS project_twin.subscriptions;
