/**
 * F45/F46 policy enforcement tests — semantic-sdd (I02 / I03).
 *
 * Executes the real policy module (integrations/pi-extension/sdd-policy.mjs)
 * against real on-disk state. These are the mechanical-enforcement contracts
 * that the Pi extension applies at the `task_complete` and dispatch boundaries.
 *
 * Run: node --test integrations/pi-extension/test/policy.test.mjs
 */

import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync as fsReadFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import {
	checkMandatoryObligations,
	DISPATCH_TOOLS,
	evaluateCompletion,
	evaluateDispatch,
	MANDATORY_OBLIGATION_IDS,
	recordVerification,
	sddEnforcing,
	validateEvidenceIntegrity,
	validateWorkerResult,
} from "../sdd-policy.mjs";

const SHA = "a".repeat(40);

function freshState({ enforcing = true, initialized = true } = {}) {
	const dir = join(tmpdir(), `sdd-policy-${Math.random().toString(36).slice(2)}`);
	mkdirSync(dir, { recursive: true });
	if (initialized) writeFileSync(join(dir, "approved-spec.digest"), `${"b".repeat(64)}\n`);
	if (enforcing) writeFileSync(join(dir, "enforce"), "");
	return dir;
}

/** Write a valid active.execution file so F45-NEG-10 runId binding passes. */
function writeActiveExecution(dir, runId = "test-run", taskId = "T1") {
	writeFileSync(
		join(dir, "active.execution"),
		JSON.stringify({ runId, taskId, phase: "A", pid: 1 }),
	);
}

function clean(dir) {
	rmSync(dir, { recursive: true, force: true });
}

const validRecord = (taskId, overrides = {}) => ({
	task_id: taskId,
	tested_sha: SHA,
	assessor_identity: "assessor-x",
	implementer_identity: "implementer-y",
	verdict: "EXPLICIT_PASS",
	evidence_digest: "c".repeat(64),
	...overrides,
});

// ── Activation safety ───────────────────────────────────────────────────────

test("inactive when state dir is not an enforcing SDD run", () => {
	const dir = freshState({ enforcing: false });
	assert.equal(sddEnforcing(dir, {}), false);
	assert.equal(evaluateCompletion({ task_id: "T1" }, dir, {}), null);
	assert.equal(evaluateDispatch("subagent", {}, dir, {}), null);
	clean(dir);
});

test("env SEMANTIC_SDD_ENFORCE=0 force-disables even when markers exist", () => {
	const dir = freshState();
	assert.equal(sddEnforcing(dir, { SEMANTIC_SDD_ENFORCE: "0" }), false);
	clean(dir);
});

// ── F45: completion interception ────────────────────────────────────────────

test("F45 blocks task_complete with no verification record", () => {
	const dir = freshState();
	writeActiveExecution(dir);
	const reason = evaluateCompletion({ task_id: "T1", summary: "done" }, dir, {});
	assert.ok(reason);
	assert.match(reason, /SDD_F45_DENIED/);
	assert.match(reason, /no independent verification record/);
	clean(dir);
});

test("F45 blocks task_complete that supplies force_with_reason", () => {
	const dir = freshState();
	writeActiveExecution(dir);
	const reason = evaluateCompletion({ task_id: "T1", force_with_reason: "urgent" }, dir, {});
	assert.ok(reason);
	assert.match(reason, /force_with_reason does not bypass F45/);
	clean(dir);
});

test("F45 blocks forceWithReason camelCase variant too", () => {
	const dir = freshState();
	writeActiveExecution(dir);
	const reason = evaluateCompletion({ task_id: "T1", forceWithReason: "urgent" }, dir, {});
	assert.ok(reason);
	assert.match(reason, /does not bypass F45/);
	clean(dir);
});

test("F45 blocks when verification verdict is not EXPLICIT_PASS", () => {
	const dir = freshState();
	writeActiveExecution(dir);
	recordVerification(dir, "T1", validRecord("T1", { verdict: "FAIL" }), "test-run");
	const reason = evaluateCompletion({ task_id: "T1" }, dir, {});
	assert.ok(reason);
	assert.match(reason, /not EXPLICIT_PASS/);
	clean(dir);
});

test("F45 blocks self-assessment (assessor == implementer)", () => {
	const dir = freshState();
	writeActiveExecution(dir);
	recordVerification(
		dir,
		"T1",
		validRecord("T1", { assessor_identity: "same", implementer_identity: "same" }),
		"test-run",
	);
	const reason = evaluateCompletion({ task_id: "T1" }, dir, {});
	assert.ok(reason);
	assert.match(reason, /not independent/);
	clean(dir);
});

test("F45 blocks verification record for a different task", () => {
	const dir = freshState();
	writeActiveExecution(dir);
	recordVerification(dir, "T1", validRecord("T2"), "test-run");
	const reason = evaluateCompletion({ task_id: "T1" }, dir, {});
	assert.ok(reason);
	assert.match(reason, /task_id/);
	clean(dir);
});

test("F45 blocks malformed verification record", () => {
	const dir = freshState();
	writeActiveExecution(dir);
	mkdirSync(join(dir, "tasks", "T1"), { recursive: true });
	writeFileSync(join(dir, "tasks", "T1", "verification.json"), "{not json");
	const reason = evaluateCompletion({ task_id: "T1" }, dir, {});
	assert.ok(reason);
	assert.match(reason, /malformed/);
	clean(dir);
});

test("F45 allows completion with valid independent verification", () => {
	const dir = freshState();
	writeActiveExecution(dir);
	recordVerification(dir, "T1", validRecord("T1"), "test-run");
	writeIndex(dir, MANDATORY_OBLIGATION_IDS);
	assert.equal(evaluateCompletion({ task_id: "T1" }, dir, {}), null);
	clean(dir);
});

test("F45 requires task_id under enforcement", () => {
	const dir = freshState();
	const reason = evaluateCompletion({ summary: "no id" }, dir, {});
	assert.ok(reason);
	assert.match(reason, /requires a task_id/);
	clean(dir);
});

// ── F45-NEG-10: runId binding ───────────────────────────────────────────────

test("F45-NEG-10 blocks when active.execution is missing", () => {
	const dir = freshState();
	// No active.execution written.
	const reason = evaluateCompletion({ task_id: "T1" }, dir, {});
	assert.ok(reason);
	assert.match(reason, /no active\.execution found/);
	clean(dir);
});

test("F45-NEG-10 blocks when active.execution is unreadable", () => {
	const dir = freshState();
	writeFileSync(join(dir, "active.execution"), "{broken json");
	const reason = evaluateCompletion({ task_id: "T1" }, dir, {});
	assert.ok(reason);
	assert.match(reason, /unreadable/);
	clean(dir);
});

test("F45-NEG-10 blocks when active.execution lacks runId", () => {
	const dir = freshState();
	writeFileSync(join(dir, "active.execution"), JSON.stringify({ taskId: "T1", phase: "A" }));
	const reason = evaluateCompletion({ task_id: "T1" }, dir, {});
	assert.ok(reason);
	assert.match(reason, /lacks a valid runId/);
	clean(dir);
});

test("F45-NEG-10 blocks when verification runId mismatches active execution", () => {
	const dir = freshState();
	writeActiveExecution(dir, "run-A", "T1");
	recordVerification(dir, "T1", validRecord("T1"), "run-B");
	const reason = evaluateCompletion({ task_id: "T1" }, dir, {});
	assert.ok(reason);
	assert.match(reason, /runId mismatch/);
	assert.match(reason, /run-B/);
	assert.match(reason, /run-A/);
	clean(dir);
});

test("F45-NEG-10 allows when runId matches (recovery within same run)", () => {
	const dir = freshState();
	writeActiveExecution(dir, "run-X", "T1");
	recordVerification(dir, "T1", validRecord("T1"), "run-X");
	writeIndex(dir, MANDATORY_OBLIGATION_IDS);
	assert.equal(evaluateCompletion({ task_id: "T1" }, dir, {}), null);
	clean(dir);
});

test("F45-NEG-10 allows when verification has no run_id field (legacy backward compat)", () => {
	const dir = freshState();
	writeActiveExecution(dir, "run-Y", "T1");
	// Record without run_id — legacy record predating F45-NEG-10.
	recordVerification(dir, "T1", validRecord("T1"));
	writeIndex(dir, MANDATORY_OBLIGATION_IDS);
	assert.equal(evaluateCompletion({ task_id: "T1" }, dir, {}), null);
	clean(dir);
});

test("F45-NEG-10 allows with supervisorOverride=true even when runId mismatches", () => {
	const dir = freshState();
	writeActiveExecution(dir, "run-A", "T1");
	recordVerification(dir, "T1", validRecord("T1"), "run-B");
	writeIndex(dir, MANDATORY_OBLIGATION_IDS);
	// Supervisor override bypasses runId binding but still requires valid verification.
	assert.equal(
		evaluateCompletion({ task_id: "T1", supervisorOverride: true }, dir, {}),
		null,
	);
	clean(dir);
});

test("F45-NEG-10 allows with supervisor_override=true (snake_case variant)", () => {
	const dir = freshState();
	writeActiveExecution(dir, "run-A", "T1");
	recordVerification(dir, "T1", validRecord("T1"), "run-B");
	writeIndex(dir, MANDATORY_OBLIGATION_IDS);
	assert.equal(
		evaluateCompletion({ task_id: "T1", supervisor_override: true }, dir, {}),
		null,
	);
	clean(dir);
});

test("F45-NEG-10 supervisor override still requires EXPLICIT_PASS verdict", () => {
	const dir = freshState();
	writeActiveExecution(dir, "run-A", "T1");
	recordVerification(dir, "T1", validRecord("T1", { verdict: "FAIL" }), "run-B");
	const reason = evaluateCompletion(
		{ task_id: "T1", supervisorOverride: true },
		dir,
		{},
	);
	assert.ok(reason);
	assert.match(reason, /not EXPLICIT_PASS/);
	clean(dir);
});

test("F45-NEG-10 supervisor override value must be boolean true (string 'yes' blocked)", () => {
	const dir = freshState();
	writeActiveExecution(dir, "run-A", "T1");
	recordVerification(dir, "T1", validRecord("T1"), "run-B");
	// String "yes" is not boolean true → runId binding applies → mismatch blocks.
	const reason = evaluateCompletion(
		{ task_id: "T1", supervisorOverride: "yes" },
		dir,
		{},
	);
	assert.ok(reason);
	assert.match(reason, /runId mismatch/);
	clean(dir);
});

// ── F46: dispatch interception (D1–D6) ──────────────────────────────────────

test("F46 recognises all D1–D5 dispatch tools", () => {
	assert.deepEqual([...DISPATCH_TOOLS].sort(), ["codemode", "mcp", "parallel", "subagent", "workflow"]);
});

test("F46 blocks every D1–D5 dispatch tool without admission", () => {
	const dir = freshState();
	for (const tool of DISPATCH_TOOLS) {
		const reason = evaluateDispatch(tool, {}, dir, {});
		assert.ok(reason, `${tool} should be blocked`);
		assert.match(reason, /SDD_F46_DENIED/);
		assert.match(reason, /without admission/);
	}
	clean(dir);
});

test("F46 blocks D6 direct `pi -p` bypass through bash", () => {
	const dir = freshState();
	const reason = evaluateDispatch("bash", { command: "pi -p 'do the thing'" }, dir, {});
	assert.ok(reason);
	assert.match(reason, /SDD_F46_DENIED/);
	assert.match(reason, /D6/);
	clean(dir);
});

test("F46 blocks `pi-bolt -p` and flag-prefixed variants", () => {
	const dir = freshState();
	for (const command of ["pi-bolt -p 'x'", "pi --model m -p 'x'", "pi -ne -p 'x'"]) {
		const reason = evaluateDispatch("bash", { command }, dir, {});
		assert.ok(reason, `should block: ${command}`);
	}
	clean(dir);
});

test("F46 allows ordinary bash (no pi -p)", () => {
	const dir = freshState();
	assert.equal(evaluateDispatch("bash", { command: "ls -la && git status" }, dir, {}), null);
	clean(dir);
});

test("F46 allows non-dispatch tools", () => {
	const dir = freshState();
	for (const tool of ["read", "edit", "write", "grep", "find", "task_plan"]) {
		assert.equal(evaluateDispatch(tool, {}, dir, {}), null, `${tool} should pass`);
	}
	clean(dir);
});

test("F46 allows dispatch once admission is active", () => {
	const dir = freshState();
	writeFileSync(
		join(dir, "active.execution"),
		JSON.stringify({ runId: "r1", taskId: "T1", phase: "A", pid: 1 }),
	);
	for (const tool of DISPATCH_TOOLS) {
		assert.equal(evaluateDispatch(tool, {}, dir, {}), null, `${tool} should pass when admitted`);
	}
	clean(dir);
});

test("F46 blocks dispatch when active.execution is corrupt", () => {
	const dir = freshState();
	writeFileSync(join(dir, "active.execution"), JSON.stringify({ nope: true }));
	const reason = evaluateDispatch("subagent", {}, dir, {});
	assert.ok(reason);
	assert.match(reason, /corrupt/);
	clean(dir);
});

test("F46 blocks dispatch when active.execution is unreadable", () => {
	const dir = freshState();
	writeFileSync(join(dir, "active.execution"), "{broken");
	const reason = evaluateDispatch("workflow", {}, dir, {});
	assert.ok(reason);
	assert.match(reason, /unreadable/);
	clean(dir);
});

// ── Serialization (single slot) ─────────────────────────────────────────────

test("F46 single slot: admission record gates all paths uniformly", () => {
	const dir = freshState();
	// No admission: every path blocked.
	assert.ok(evaluateDispatch("subagent", {}, dir, {}));
	assert.ok(evaluateDispatch("workflow", {}, dir, {}));
	assert.ok(evaluateDispatch("mcp", {}, dir, {}));
	// One admission: all paths allowed (the slot is exclusive by the gate itself).
	writeFileSync(
		join(dir, "active.execution"),
		JSON.stringify({ runId: "r1", taskId: "T1", phase: "A", pid: 1 }),
	);
	assert.equal(evaluateDispatch("subagent", {}, dir, {}), null);
	assert.equal(evaluateDispatch("workflow", {}, dir, {}), null);
	clean(dir);
});

// ── I07/W-INT-4: structured worker result validation ───────────────────────

const validPacket = () => ({
	id: "flow-1",
	name: "Test Flow",
	nodes: [
		{ id: "n1", model: "gpt-4", provider: "openai", prompt: "do something" },
	],
});

test("I07 validateWorkerResult accepts a valid packet", () => {
	const result = validateWorkerResult(validPacket());
	assert.equal(result.valid, true);
});

test("I07 validateWorkerResult rejects null input", () => {
	const result = validateWorkerResult(null);
	assert.equal(result.valid, false);
	assert.match(result.error, /non-null object/);
});

test("I07 validateWorkerResult rejects missing required field 'id'", () => {
	const pkt = validPacket();
	delete pkt.id;
	const result = validateWorkerResult(pkt);
	assert.equal(result.valid, false);
	assert.match(result.error, /Missing required field: id/);
});

test("I07 validateWorkerResult rejects empty nodes array", () => {
	const pkt = validPacket();
	pkt.nodes = [];
	const result = validateWorkerResult(pkt);
	assert.equal(result.valid, false);
	assert.match(result.error, /non-empty array/);
});

test("I07 validateWorkerResult rejects node missing 'prompt'", () => {
	const pkt = validPacket();
	delete pkt.nodes[0].prompt;
	const result = validateWorkerResult(pkt);
	assert.equal(result.valid, false);
	assert.match(result.error, /nodes\[0\] missing required field: prompt/);
});

test("I07 validateWorkerResult rejects invalid edges", () => {
	const pkt = validPacket();
	pkt.edges = [{ id: "e1", source: "n1" }]; // missing target
	const result = validateWorkerResult(pkt);
	assert.equal(result.valid, false);
	assert.match(result.error, /edges\[0\] missing required field: target/);
});

// ── I07/W-INT-4: evidence integrity validation ─────────────────────────────

test("I07 validateEvidenceIntegrity passes on matching digest", () => {
	const dir = freshState({ enforcing: false, initialized: false });
	const filePath = join(dir, "evidence.txt");
	writeFileSync(filePath, "test content");
	const digest = createHash("sha256").update(fsReadFileSync(filePath)).digest("hex");
	const result = validateEvidenceIntegrity(filePath, digest);
	assert.equal(result.valid, true);
	clean(dir);
});

test("I07 validateEvidenceIntegrity blocks on digest mismatch", () => {
	const dir = freshState({ enforcing: false, initialized: false });
	const filePath = join(dir, "evidence.txt");
	writeFileSync(filePath, "test content");
	const result = validateEvidenceIntegrity(filePath, "0".repeat(64));
	assert.equal(result.valid, false);
	assert.match(result.error, /digest mismatch/);
	clean(dir);
});

test("I07 validateEvidenceIntegrity blocks on missing file", () => {
	const result = validateEvidenceIntegrity("/nonexistent/path/evidence.txt", "a".repeat(64));
	assert.equal(result.valid, false);
	assert.match(result.error, /not found/);
});

// ── I07/W-INT-4: evidence integrity in evaluateCompletion ──────────────────

test("I07 F45 blocks completion when evidence_digest has no matching file", () => {
	const dir = freshState();
	writeActiveExecution(dir);
	// Create an empty evidence directory — this signals that evidence is expected
	// but no files match the recorded digest.
	const evidenceDir = join(dir, "tasks", "T1", "evidence");
	mkdirSync(evidenceDir, { recursive: true });
	recordVerification(
		dir,
		"T1",
		validRecord("T1", { evidence_digest: "f".repeat(64) }),
		"test-run",
	);
	const reason = evaluateCompletion({ task_id: "T1" }, dir, {});
	assert.ok(reason);
	assert.match(reason, /evidence/);
	clean(dir);
});

test("I07 F45 blocks completion when evidence file digest mismatches", () => {
	const dir = freshState();
	writeActiveExecution(dir);
	const evidenceDir = join(dir, "tasks", "T1", "evidence");
	mkdirSync(evidenceDir, { recursive: true });
	writeFileSync(join(evidenceDir, "result.json"), "tampered content");
	recordVerification(
		dir,
		"T1",
		validRecord("T1", { evidence_digest: "e".repeat(64) }),
		"test-run",
	);
	const reason = evaluateCompletion({ task_id: "T1" }, dir, {});
	assert.ok(reason);
	assert.match(reason, /evidence/);
	clean(dir);
});

test("I07 F45 allows completion when evidence digest matches a file in evidence dir", () => {
	const dir = freshState();
	writeActiveExecution(dir);
	const evidenceDir = join(dir, "tasks", "T1", "evidence");
	mkdirSync(evidenceDir, { recursive: true });
	const evidenceFile = join(evidenceDir, "result.json");
	writeFileSync(evidenceFile, "good content");
	const digest = createHash("sha256").update(fsReadFileSync(evidenceFile)).digest("hex");
	recordVerification(
		dir,
		"T1",
		validRecord("T1", { evidence_digest: digest }),
		"test-run",
	);
	writeIndex(dir, MANDATORY_OBLIGATION_IDS);
	assert.equal(evaluateCompletion({ task_id: "T1" }, dir, {}), null);
	clean(dir);
});

// ── I07/W-INT-4: verification record file permissions ──────────────────────

test("I07 recordVerification sets 0600 permissions on verification record", () => {
	const dir = freshState({ enforcing: false, initialized: false });
	const path = recordVerification(dir, "T1", validRecord("T1"), "run-1");
	const mode = statSync(path).mode & 0o777;
	assert.equal(mode, 0o600);
	clean(dir);
});

// ── Mandatory obligations gate (§5.1.3 completion acceptance predicates) ────
// These tests demonstrate the 6 mandatory regression scenarios (A–F) that
// prevent premature termination when runtime acceptance evidence is missing.

/** Write a minimal INDEX.json covering the given obligation IDs. */
function writeIndex(stateDir, coveredIds = []) {
	const dir = join(stateDir, "evidence", "runtime-acceptance");
	mkdirSync(dir, { recursive: true });
	const artifacts = coveredIds.map((id) => ({
		artifact: `${id}_evidence.json`,
		sha256: "a".repeat(64),
		description: `Evidence for ${id}`,
	}));
	writeFileSync(join(dir, "INDEX.json"), JSON.stringify({ artifacts }, null, 2));
}

test("Scenario A: implementation complete but integration verification pending → blocks completion", () => {
	const dir = freshState();
	writeActiveExecution(dir);
	recordVerification(dir, "T1", validRecord("T1"), "test-run");
	// No INDEX.json at all → mandatory obligations unsatisfied.
	const reason = evaluateCompletion({ task_id: "T1" }, dir, {});
	assert.ok(reason);
	assert.match(reason, /mandatory runtime acceptance obligations not satisfied/);
	clean(dir);
});

test("Scenario A: partial obligations covered still blocks completion", () => {
	const dir = freshState();
	writeActiveExecution(dir);
	recordVerification(dir, "T1", validRecord("T1"), "test-run");
	// Only AT01 and AT02 covered; I04 and F45 missing.
	writeIndex(dir, ["AT01", "AT02"]);
	const reason = evaluateCompletion({ task_id: "T1" }, dir, {});
	assert.ok(reason);
	assert.match(reason, /mandatory runtime acceptance obligations not satisfied/);
	assert.match(reason, /I04/);
	assert.match(reason, /F45/);
	clean(dir);
});

test("Scenario D: agent declares premature completion → evaluateCompletion rejects", () => {
	const dir = freshState();
	writeActiveExecution(dir);
	recordVerification(dir, "T1", validRecord("T1"), "test-run");
	// INDEX exists but covers none of the mandatory IDs.
	writeIndex(dir, []);
	const reason = evaluateCompletion({ task_id: "T1" }, dir, {});
	assert.ok(reason);
	assert.match(reason, /SDD_F45_DENIED/);
	assert.match(reason, /mandatory runtime acceptance obligations/);
	clean(dir);
});

test("Scenario F: all mandatory obligations accepted → completion permitted", () => {
	const dir = freshState();
	writeActiveExecution(dir);
	recordVerification(dir, "T1", validRecord("T1"), "test-run");
	writeIndex(dir, MANDATORY_OBLIGATION_IDS);
	assert.equal(evaluateCompletion({ task_id: "T1" }, dir, {}), null);
	clean(dir);
});

test("Scenario F: obligations matched via description field", () => {
	const dir = freshState();
	writeActiveExecution(dir);
	recordVerification(dir, "T1", validRecord("T1"), "test-run");
	// Use description-based matching instead of filename prefix.
	const evidenceDir = join(dir, "evidence", "runtime-acceptance");
	mkdirSync(evidenceDir, { recursive: true });
	const index = {
		artifacts: [
			{ artifact: "integrated-acceptance.json", sha256: "a".repeat(64), description: "Covers AT01, AT02, I04, F45 integrated acceptance" },
		],
	};
	writeFileSync(join(evidenceDir, "INDEX.json"), JSON.stringify(index, null, 2));
	assert.equal(evaluateCompletion({ task_id: "T1" }, dir, {}), null);
	clean(dir);
});

test("checkMandatoryObligations returns missing list when INDEX absent", () => {
	const dir = freshState({ enforcing: false, initialized: false });
	const result = checkMandatoryObligations(dir);
	assert.equal(result.satisfied, false);
	assert.deepEqual(result.missing.sort(), [...MANDATORY_OBLIGATION_IDS].sort());
	assert.match(result.reason, /INDEX not found/);
	clean(dir);
});

test("checkMandatoryObligations returns satisfied when all covered", () => {
	const dir = freshState({ enforcing: false, initialized: false });
	writeIndex(dir, MANDATORY_OBLIGATION_IDS);
	const result = checkMandatoryObligations(dir);
	assert.equal(result.satisfied, true);
	assert.deepEqual(result.missing, []);
	clean(dir);
});

test("checkMandatoryObligations handles malformed INDEX gracefully", () => {
	const dir = freshState({ enforcing: false, initialized: false });
	const evidenceDir = join(dir, "evidence", "runtime-acceptance");
	mkdirSync(evidenceDir, { recursive: true });
	writeFileSync(join(evidenceDir, "INDEX.json"), "{not valid json");
	const result = checkMandatoryObligations(dir);
	assert.equal(result.satisfied, false);
	assert.match(result.reason, /malformed/);
	clean(dir);
});

test("checkMandatoryObligations rejects SATISFIED_BY_DESIGN verdict in artifact file", () => {
	const dir = freshState({ enforcing: false, initialized: false });
	const evidenceDir = join(dir, "evidence", "runtime-acceptance");
	mkdirSync(evidenceDir, { recursive: true });
	// Write an artifact with a non-passing verdict
	writeFileSync(
		join(evidenceDir, "AT02_sbd_test.json"),
		JSON.stringify({ verdict: "SATISFIED_BY_DESIGN", description: "placeholder" }),
	);
	// INDEX references it covering AT02
	writeFileSync(
		join(evidenceDir, "INDEX.json"),
		JSON.stringify({
			artifacts: [
				{ artifact: "AT02_sbd_test.json", description: "AT02 coverage" },
				{ artifact: "AT01_placeholder.jsonl", description: "AT01" },
				{ artifact: "I04_placeholder.jsonl", description: "I04" },
				{ artifact: "F45_placeholder.jsonl", description: "F45" },
			],
		}),
	);
	const result = checkMandatoryObligations(dir);
	assert.equal(result.satisfied, false, "should reject SATISFIED_BY_DESIGN");
	assert.match(result.reason, /non-passing verdicts/i);
	assert.match(result.reason, /SATISFIED_BY_DESIGN/);
	clean(dir);
});

test("checkMandatoryObligations rejects NOT_EXECUTED verdict in INDEX entry", () => {
	const dir = freshState({ enforcing: false, initialized: false });
	const evidenceDir = join(dir, "evidence", "runtime-acceptance");
	mkdirSync(evidenceDir, { recursive: true });
	writeFileSync(
		join(evidenceDir, "INDEX.json"),
		JSON.stringify({
			artifacts: [
				{ artifact: "AT02_ne_test.jsonl", description: "AT02", verdict: "NOT_EXECUTED" },
				{ artifact: "AT01_placeholder.jsonl", description: "AT01" },
				{ artifact: "I04_placeholder.jsonl", description: "I04" },
				{ artifact: "F45_placeholder.jsonl", description: "F45" },
			],
		}),
	);
	const result = checkMandatoryObligations(dir);
	assert.equal(result.satisfied, false, "should reject NOT_EXECUTED");
	assert.match(result.reason, /non-passing verdicts/i);
	assert.match(result.reason, /NOT_EXECUTED/);
	clean(dir);
});