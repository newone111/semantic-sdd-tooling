/**
 * sdd-policy.mjs — pure enforcement policy for semantic-sdd (F45 / F46).
 *
 * Deliberately free of non-Node imports so it can be executed and tested
 * directly (`node --test`), independent of the Pi runtime.
 *
 * Consumed by integrations/pi-extension/sdd-enforcement.ts.
 *
 * ACTIVATION (fail-safe): enforcement is OFF unless the run is explicitly
 * enforcing — `$STATE/enforce` present alongside `$STATE/approved-spec.digest`,
 * or SEMANTIC_SDD_ENFORCE=1. Non-SDD sessions are never blocked.
 */

import { createHash } from "node:crypto";
import { chmodSync, existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

/** Dispatch tool names constituting D1–D5 (D6 is bash `pi -p`). */
export const DISPATCH_TOOLS = new Set(["subagent", "parallel", "codemode", "workflow", "mcp"]);

/**
 * I07/W-INT-4: Validate a worker result object against the packet schema.
 *
 * Lightweight structural validation covering the required fields and types
 * from scripts/semantic-sdd/packet.schema.json without external dependencies.
 * Returns `{ valid: true }` on success or `{ valid: false, error: string }`.
 */
export function validateWorkerResult(result) {
	if (!result || typeof result !== "object") {
		return { valid: false, error: "Worker result must be a non-null object." };
	}
	// Required top-level fields per packet.schema.json.
	for (const field of ["id", "name", "nodes"]) {
		if (!(field in result)) {
			return { valid: false, error: `Missing required field: ${field}` };
		}
	}
	if (typeof result.id !== "string" || result.id.length < 1) {
		return { valid: false, error: "Field 'id' must be a non-empty string." };
	}
	if (typeof result.name !== "string" || result.name.length < 1) {
		return { valid: false, error: "Field 'name' must be a non-empty string." };
	}
	if (!Array.isArray(result.nodes) || result.nodes.length < 1) {
		return { valid: false, error: "Field 'nodes' must be a non-empty array." };
	}
	// Validate each node has required fields.
	for (let i = 0; i < result.nodes.length; i++) {
		const node = result.nodes[i];
		if (!node || typeof node !== "object") {
			return { valid: false, error: `nodes[${i}] must be an object.` };
		}
		for (const nf of ["id", "model", "provider", "prompt"]) {
			if (!(nf in node)) {
				return { valid: false, error: `nodes[${i}] missing required field: ${nf}` };
			}
			if (typeof node[nf] !== "string" || node[nf].length < 1) {
				return { valid: false, error: `nodes[${i}].${nf} must be a non-empty string.` };
			}
		}
	}
	// Validate edges if present.
	if ("edges" in result && result.edges != null) {
		if (!Array.isArray(result.edges)) {
			return { valid: false, error: "Field 'edges' must be an array when present." };
		}
		for (let i = 0; i < result.edges.length; i++) {
			const edge = result.edges[i];
			if (!edge || typeof edge !== "object") {
				return { valid: false, error: `edges[${i}] must be an object.` };
			}
			for (const ef of ["id", "source", "target"]) {
				if (!(ef in edge)) {
					return { valid: false, error: `edges[${i}] missing required field: ${ef}` };
				}
				if (typeof edge[ef] !== "string" || edge[ef].length < 1) {
					return { valid: false, error: `edges[${i}].${ef} must be a non-empty string.` };
				}
			}
		}
	}
	return { valid: true };
}

/**
 * I07/W-INT-4: Validate evidence file integrity by comparing its SHA-256
 * digest against an expected value. Returns `{ valid: true }` on match,
 * or `{ valid: false, error: string }` on mismatch, missing file, or read error.
 */
export function validateEvidenceIntegrity(evidencePath, expectedDigest) {
	if (typeof evidencePath !== "string" || !evidencePath) {
		return { valid: false, error: "Evidence path must be a non-empty string." };
	}
	if (typeof expectedDigest !== "string" || !expectedDigest) {
		return { valid: false, error: "Expected digest must be a non-empty string." };
	}
	if (!existsSync(evidencePath)) {
		return { valid: false, error: `Evidence file not found: ${evidencePath}` };
	}
	try {
		const content = readFileSync(evidencePath);
		const actual = createHash("sha256").update(content).digest("hex");
		if (actual !== expectedDigest) {
			return {
				valid: false,
				error: `Evidence digest mismatch for ${evidencePath}: expected ${expectedDigest}, got ${actual}.`,
			};
		}
		return { valid: true };
	} catch (err) {
		return { valid: false, error: `Failed to read evidence file ${evidencePath}: ${String(err)}` };
	}
}

/**
 * Mandatory runtime acceptance obligation IDs that must have corresponding
 * evidence in evidence/runtime-acceptance/INDEX.json before any task completion
 * is permitted under SDD enforcement.
 *
 * These map to SPEC §5.1.3 completion acceptance predicates. The agent previously
 * declared completion based on "all implementation tasks done" rather than
 * "all mandatory acceptance criteria satisfied" — this list is the mechanical
 * guard against that regression.
 */
export const MANDATORY_OBLIGATION_IDS = [
	"AT01",
	"AT02",
	"I04",
	"F45",
];

/**
 * Check whether all mandatory runtime acceptance obligations have corresponding
 * evidence recorded in the INDEX.json artifact ledger.
 *
 * Returns `{ satisfied: true }` when every mandatory obligation has at least one
 * matching artifact entry, or `{ satisfied: false, missing: string[], reason: string }`
 * listing which obligations lack evidence.
 *
 * This is the mechanical fix for the premature termination root cause: the agent
 * previously declared completion without verifying that runtime acceptance tests
 * had actually been executed and recorded.
 */
export function checkMandatoryObligations(stateDir) {
	const indexPath = join(stateDir, "evidence", "runtime-acceptance", "INDEX.json");
	if (!existsSync(indexPath)) {
		return {
			satisfied: false,
			missing: [...MANDATORY_OBLIGATION_IDS],
			reason: `Runtime acceptance INDEX not found at ${indexPath}`,
		};
	}
	let index;
	try {
		index = JSON.parse(readFileSync(indexPath, "utf8"));
	} catch (error) {
		return {
			satisfied: false,
			missing: [...MANDATORY_OBLIGATION_IDS],
			reason: `Runtime acceptance INDEX is malformed: ${String(error)}`,
		};
	}
	const artifacts = Array.isArray(index.artifacts) ? index.artifacts : [];
	// Build a set of obligation IDs covered by existing artifacts.
	// An artifact covers an obligation if its filename starts with the ID
	// (e.g., "AT01_..." covers "AT01") or if its description/text mentions it.
	const covered = new Set();
	for (const entry of artifacts) {
		const name = typeof entry.artifact === "string" ? entry.artifact : "";
		const desc = typeof entry.description === "string" ? entry.description : "";
		for (const id of MANDATORY_OBLIGATION_IDS) {
			if (name.startsWith(id) || desc.includes(id)) {
				covered.add(id);
			}
		}
	}
	const missing = MANDATORY_OBLIGATION_IDS.filter((id) => !covered.has(id));
	if (missing.length > 0) {
		return {
			satisfied: false,
			missing,
			reason: `Mandatory runtime acceptance obligations lack evidence: ${missing.join(", ")}`,
		};
	}

	// Content-level verdict validation: reject artifacts whose verdict is a
	// non-passing placeholder (SATISFIED_BY_DESIGN, NOT_EXECUTED). These were
	// previously accepted because only filename/description matching was checked.
	// Authorized equivalences: PASS, EXPLICIT_PASS, IMPLEMENTATION_CONFORMANT_FOR_AUTHORIZED_SCOPE,
	// SATISFIED_BY_EXISTING_IMPLEMENTATION, FINDING (for finding-type artifacts).
	const REJECTED_VERDICTS = new Set(["SATISFIED_BY_DESIGN", "NOT_EXECUTED"]);
	const rejected = [];
	for (const entry of artifacts) {
		const name = typeof entry.artifact === "string" ? entry.artifact : "";
		const desc = typeof entry.description === "string" ? entry.description : "";
		const matchesMandatory = MANDATORY_OBLIGATION_IDS.some(
			(id) => name.startsWith(id) || desc.includes(id),
		);
		if (!matchesMandatory) continue;

		// Check verdict field in the artifact entry itself.
		const verdict = typeof entry.verdict === "string" ? entry.verdict : "";
		if (REJECTED_VERDICTS.has(verdict)) {
			rejected.push(`${name || "(unnamed)"}: verdict=${verdict}`);
			continue;
		}

		// Check verdict inside the referenced artifact file (JSON only).
		if (name.endsWith(".json")) {
			const artifactPath = join(stateDir, "evidence", "runtime-acceptance", name);
			if (existsSync(artifactPath)) {
				try {
					const content = JSON.parse(readFileSync(artifactPath, "utf8"));
					const fileVerdict = typeof content?.verdict === "string" ? content.verdict : "";
					if (REJECTED_VERDICTS.has(fileVerdict)) {
						rejected.push(`${name}: file-verdict=${fileVerdict}`);
					}
				} catch {
					// Non-parseable JSON is not a verdict failure; skip.
				}
			}
		}
	}
	if (rejected.length > 0) {
		return {
			satisfied: false,
			missing: [],
			reason: `Mandatory obligation artifacts have non-passing verdicts: ${rejected.join("; ")}`,
		};
	}

	return { satisfied: true, missing: [], reason: "OK" };
}

/** Enforcement is active only for an explicitly enforcing SDD run. */
export function sddEnforcing(stateDir, env = process.env) {
	if (env.SEMANTIC_SDD_ENFORCE === "1") return true;
	if (env.SEMANTIC_SDD_ENFORCE === "0") return false;
	return (
		existsSync(join(stateDir, "approved-spec.digest")) &&
		existsSync(join(stateDir, "enforce"))
	);
}

/**
 * F45: completion check. Returns `null` to allow, else a block reason.
 * Independent of whether the worker ever called an SDD tool: this runs at the
 * tool-call boundary for `task_complete`.
 *
 * F45-NEG-10: binds verification to the active execution runId so that
 * Session B cannot complete Session A's verified task. A supervisor may
 * explicitly override this binding via `supervisorOverride` in the input.
 */
export function evaluateCompletion(input, stateDir, env = process.env) {
	if (!sddEnforcing(stateDir, env)) return null;

	const taskId = typeof input?.task_id === "string" ? input.task_id : "";
	if (!taskId) {
		return "SDD_F45_DENIED: task_complete requires a task_id under SDD enforcement.";
	}

	// F45-NEG-10: read authoritative runId from active.execution (fail closed).
	const supervisorOverride =
		input && (input.supervisorOverride === true || input.supervisor_override === true);
	if (!supervisorOverride) {
		const activePath = join(stateDir, "active.execution");
		if (!existsSync(activePath)) {
			return (
				`SDD_F45_DENIED: task ${taskId} completion blocked — no active.execution found. ` +
				"An active admission is required to bind verification to a run."
			);
		}
		let active;
		try {
			active = JSON.parse(readFileSync(activePath, "utf8"));
		} catch (error) {
			return `SDD_F45_DENIED: active.execution is unreadable (${String(error)}); blocking completion.`;
		}
		if (typeof active.runId !== "string" || !active.runId) {
			return "SDD_F45_DENIED: active.execution lacks a valid runId; blocking completion.";
		}

		const verificationPath = join(stateDir, "tasks", taskId, "verification.json");
		if (existsSync(verificationPath)) {
			let record;
			try {
				record = JSON.parse(readFileSync(verificationPath, "utf8"));
			} catch {
				// Malformed record will be caught by the existing check below.
			}
			if (record && typeof record.run_id === "string" && record.run_id !== active.runId) {
				return (
					`SDD_F45_DENIED: runId mismatch — verification was recorded under run ` +
					`${record.run_id} but active execution is ${active.runId}.`
				);
			}
		}
	}

	const verificationPath = join(stateDir, "tasks", taskId, "verification.json");
	if (!existsSync(verificationPath)) {
		const forced =
			input && ("force_with_reason" in input || "forceWithReason" in input)
				? " force_with_reason does not bypass F45."
				: "";
		return (
			`SDD_F45_DENIED: task ${taskId} has no independent verification record ` +
			`(${verificationPath}). Run sdd_verify / sddctl verify with a distinct assessor before completing.${forced}`
		);
	}

	let record;
	try {
		record = JSON.parse(readFileSync(verificationPath, "utf8"));
	} catch (error) {
		return `SDD_F45_DENIED: verification record for ${taskId} is malformed: ${String(error)}`;
	}

	if (record.verdict !== "EXPLICIT_PASS") {
		return `SDD_F45_DENIED: verification verdict for ${taskId} is ${String(record.verdict)}, not EXPLICIT_PASS.`;
	}

	// I07/W-INT-4: evidence integrity check — only validate when evidence files
	// are explicitly referenced or when evidence directory exists. Records with
	// only evidence_digest (no path/dir) are allowed for backward compatibility.
	if (typeof record.evidence_digest === "string" && record.evidence_digest) {
		const evidenceDir = join(stateDir, "tasks", taskId, "evidence");
		const evidencePath =
			typeof record.evidence_path === "string" && record.evidence_path
				? record.evidence_path
				: null;
		const evidenceDirExists = existsSync(evidenceDir);
		
		// Only perform integrity check if evidence files are expected to exist.
		if (evidencePath || evidenceDirExists) {
			if (evidencePath) {
				// Explicit evidence_path recorded — validate it.
				const integrity = validateEvidenceIntegrity(evidencePath, record.evidence_digest);
				if (!integrity.valid) {
					return `SDD_F45_DENIED: evidence integrity check failed for ${taskId}: ${integrity.error}`;
				}
			} else if (evidenceDirExists) {
				// Evidence directory exists — scan for a matching file.
				let found = false;
				try {
					const entries = readdirSync(evidenceDir);
					for (const entry of entries) {
						const fp = join(evidenceDir, entry);
						const check = validateEvidenceIntegrity(fp, record.evidence_digest);
						if (check.valid) {
							found = true;
							break;
						}
					}
				} catch {
					// If we can't read the dir, treat as missing evidence.
				}
				if (!found) {
					return (
						`SDD_F45_DENIED: no evidence file in ${evidenceDir} matches digest ` +
						`${record.evidence_digest} for ${taskId}.`
					);
				}
			}
		}
		// If neither evidence_path nor evidence directory exists, skip validation
		// (allows legacy records with evidence_digest but no stored files).
	}
	if (record.task_id !== taskId) {
		return `SDD_F45_DENIED: verification record task_id ${String(record.task_id)} != ${taskId}.`;
	}
	if (typeof record.assessor_identity !== "string" || typeof record.implementer_identity !== "string") {
		return `SDD_F45_DENIED: verification record for ${taskId} lacks assessor/implementer identity.`;
	}
	if (record.assessor_identity === record.implementer_identity) {
		return `SDD_F45_DENIED: assessor and implementer are the same identity for ${taskId} — not independent.`;
	}

	// ── Mandatory obligations gate (§5.1.3 completion acceptance predicates) ──
	// After all per-task verification passes, check that ALL mandatory runtime
	// acceptance obligations have evidence. This prevents the premature
	// termination regression where the agent declared completion while
	// AT01/AT02/I04/F45 acceptance tests remained unexecuted.
	// Placed last so per-task defects (wrong identity, bad verdict, etc.)
	// surface first with their specific error messages.
	const obligations = checkMandatoryObligations(stateDir);
	if (!obligations.satisfied) {
		return (
			`SDD_F45_DENIED: mandatory runtime acceptance obligations not satisfied. ` +
			`${obligations.reason}. Execute and record all required acceptance tests before completing.`
		);
	}

	return null;
}

/**
 * F46: dispatch check. Returns `null` to allow, else a block reason.
 * Single exclusive slot — an active execution record means the caller admitted.
 */
export function evaluateDispatch(toolName, input, stateDir, env = process.env) {
	if (!sddEnforcing(stateDir, env)) return null;

	// D6: direct CLI bypass through bash.
	if (toolName === "bash") {
		const command = typeof input?.command === "string" ? input.command : "";
		// Match `pi`/`pi-bolt` followed by its own segment containing a `-p` flag.
		// `[^|;&\n]*` lets flag values through (`pi --model m -p 'x'`), while the
		// command separators stop the match from spanning into another command.
		if (/(^|[\s(;&|])pi(-bolt)?\b[^|;&\n]*\s-p(\s|$)/.test(command)) {
			return (
				"SDD_F46_DENIED: direct `pi -p` dispatch is not permitted inside an enforcing SDD domain. " +
				"Use sddctl run / sdd_* tools so admission is enforced (D6)."
			);
		}
		return null;
	}

	if (!DISPATCH_TOOLS.has(toolName)) return null;

	const activePath = join(stateDir, "active.execution");
	if (!existsSync(activePath)) {
		return (
			`SDD_F46_DENIED: ${toolName} dispatch attempted without admission (D1–D5). ` +
			"Call sdd_admit (or sddctl admit) first so exclusive admission and serialization are enforced."
		);
	}
	try {
		const active = JSON.parse(readFileSync(activePath, "utf8"));
		if (typeof active.runId !== "string" || typeof active.taskId !== "string") {
			return "SDD_F46_DENIED: active.execution is corrupt; reconcile before dispatch.";
		}
	} catch (error) {
		return `SDD_F46_DENIED: active.execution is unreadable (${String(error)}); blocking dispatch.`;
	}
	return null;
}

/**
 * Persist a verification record after EXPLICIT_PASS, enabling completion.
 *
 * F45-NEG-10: accepts an optional `runId` that is stored as `run_id` in the
 * record so evaluateCompletion can bind verification to the originating run.
 */
export function recordVerification(stateDir, taskId, record, runId) {
	const dir = join(stateDir, "tasks", taskId);
	mkdirSync(dir, { recursive: true });
	const path = join(dir, "verification.json");
	const payload = { ...record };
	if (typeof runId === "string" && runId) {
		payload.run_id = runId;
	}
	writeFileSync(path, `${JSON.stringify(payload, null, 2)}\n`, "utf8");
	// I07/W-INT-4: restrict verification record permissions to owner-only.
	try {
		chmodSync(path, 0o600);
	} catch {
		// Non-fatal on platforms that don't support chmod; enforcement still holds.
	}
	return path;
}
