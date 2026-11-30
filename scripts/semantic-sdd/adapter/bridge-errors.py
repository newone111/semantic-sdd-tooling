"""SDD Bridge Error Taxonomy (F43-D).

Maps leafi-provider-bridge.cjs exit codes to SDD error categories so the DAG
runner can distinguish non-retryable configuration failures from transient
runtime errors.

Exit code contract (leafi-provider-bridge.cjs):
  78 — binding or configuration error (missing root, bad slot, invalid URL,
       corrupt descriptor JSON). Non-retryable without external correction.
   1 — generic Node.js runtime failure (unhandled exception, missing module,
       provider unreachable at bind time). Potentially retryable.
 other — unknown failure; treat as non-retryable until classified.

This module is the single source of truth for bridge error classification.
The DAG runner imports classify_bridge_exit() and uses the returned category
to decide retry vs. terminal-fail behaviour.
"""

from __future__ import annotations

# --- Public constants ---------------------------------------------------------

SDD_BRIDGE_BIND_FAILURE = "SDD_BRIDGE_BIND_FAILURE"
"""Non-retryable: bridge could not bind the provider (config/env error)."""

SDD_BRIDGE_RUNTIME_FAILURE = "SDD_BRIDGE_RUNTIME_FAILURE"
"""Potentially retryable: bridge started but failed at runtime."""

SDD_BRIDGE_UNKNOWN_FAILURE = "SDD_BRIDGE_UNKNOWN_FAILURE"
"""Unclassified exit code; default to non-retryable."""

# Exit code → (category, retryable)
_EXIT_MAP: dict[int, tuple[str, bool]] = {
    78: (SDD_BRIDGE_BIND_FAILURE, False),
    1: (SDD_BRIDGE_RUNTIME_FAILURE, True),
}


def classify_bridge_exit(code: int) -> tuple[str, bool]:
    """Return ``(category, retryable)`` for a bridge process exit code.

    Parameters
    ----------
    code:
        Process exit code from leafi-provider-bridge.cjs.

    Returns
    -------
    tuple[str, bool]
        ``(SDD_BRIDGE_*_FAILURE constant, True if the DAG runner should
        consider retrying the step)``.
    """
    return _EXIT_MAP.get(code, (SDD_BRIDGE_UNKNOWN_FAILURE, False))


def is_retryable(category: str) -> bool:
    """Convenience predicate over a category string."""
    return category == SDD_BRIDGE_RUNTIME_FAILURE
