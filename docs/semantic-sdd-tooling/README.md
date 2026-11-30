# Semantic SDD Tooling — Documentation Index

Shared Pi/Pi-bolt engineering tooling: Claude execution control, permanent
instruction protocol, provider/model/reasoning configuration, continuous
autonomous SDD execution, deterministic F45/F46 enforcement, independent
verification, recovery, and optional semantic workflows (Leafi, Ix, Open
Ontologies).

- Accepted tooling revision: `70678be5aefba3e41ea3b7c0b499d274adcdb880`
  (baseline `8354fe364e4085fc1584e05c6359cec6cc79d653` is an ancestor)
- Ledger: 119 requirements — 113 PASS / 6 DEFERRED (live provider validation
  NOT_EXECUTED per operator restriction) / 0 FAIL
- First operational consumer: Arish-v5 (`/home/gotcha/repos/Arish-v5`)

## Documents

| File | Purpose |
|------|---------|
| [INSTALLATION.md](INSTALLATION.md) | Prerequisites, permanent checkout, bootstrap, consumer integration |
| [HOW-TO-USE.md](HOW-TO-USE.md) | Daily operator usage: ordinary dev, config, SPEC authoring, autonomous execution, recovery |
| [CONFIGURATION.md](CONFIGURATION.md) | Provider/model/reasoning-effort config, inheritance, precedence, persistence |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Components, boundaries, state layout, enforcement design (F45/F46) |
| [IMPLEMENTATION-GUIDE.md](IMPLEMENTATION-GUIDE.md) | How the implementation works internally: adapter, extension, dag-runner, gates |
| [OPERATIONS.md](OPERATIONS.md) | Runbook: status, recovery, audit, lifecycle, evidence, upgrade |
| [DEACTIVATION-AND-ROLLBACK.md](DEACTIVATION-AND-ROLLBACK.md) | Disabling enforcement, detaching consumers, rollback, cleanup |
| [ACCEPTANCE-AND-LIMITATIONS.md](ACCEPTANCE-AND-LIMITATIONS.md) | Acceptance summary, ledger pointer, remaining limitations |

## Key facts

- Enforcement is **dormant by default**; non-SDD sessions are never blocked.
- All mutable state honors `SEMANTIC_SDD_STATE_DIR` (default `/tmp/semantic-sdd`);
  consumers MUST set a repo-local state dir (see CONFIGURATION.md).
- Zero provider tokens were consumed during the entire acceptance program.
