"""Cryptographic pseudonymization and tamper-evident ledger hash utilities."""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

GENESIS_PREV_HASH = "0" * 64


def pseudonymize_subject(raw_subject_id: str, salt: str = "uupdp-default-salt") -> str:
    """Deterministically pseudonymize a raw data-subject ID using HMAC-SHA256.

    Raw identifiers (NIK, email, account ID) are never persisted in the decision ledger.
    """
    cleaned = raw_subject_id.strip()
    if not cleaned:
        raise ValueError("raw_subject_id must be a non-empty string")
    digest = hmac.new(
        key=salt.encode("utf-8"),
        msg=cleaned.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).hexdigest()
    return f"subj_{digest[:32]}"


def canonical_json(payload: dict[str, Any]) -> str:
    """Serialize dictionary deterministically for reproducible hashing."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def compute_record_hash(
    *,
    decision_id: str,
    agent_id: str,
    agent_version: str,
    subject_hash: str,
    purpose: str,
    outcome: str,
    confidence: float,
    risk_tier: str,
    automated_only: bool,
    profiling_used: bool,
    legal_or_significant_effect: bool,
    requires_human_review: bool,
    input_features_summary: dict[str, Any],
    rationale: str,
    model_metadata: dict[str, Any],
    created_at: str,
    prev_hash: str,
    blocked_by_optout: bool,
    linked_objection_id: str | None,
) -> str:
    """Compute SHA-256 digest linking the current decision record to `prev_hash`."""
    material = {
        "decision_id": decision_id,
        "agent_id": agent_id,
        "agent_version": agent_version,
        "subject_hash": subject_hash,
        "purpose": purpose,
        "outcome": outcome,
        "confidence": round(float(confidence), 6),
        "risk_tier": risk_tier,
        "automated_only": automated_only,
        "profiling_used": profiling_used,
        "legal_or_significant_effect": legal_or_significant_effect,
        "requires_human_review": requires_human_review,
        "input_features_summary": input_features_summary,
        "rationale": rationale,
        "model_metadata": model_metadata,
        "created_at": created_at,
        "prev_hash": prev_hash,
        "blocked_by_optout": blocked_by_optout,
        "linked_objection_id": linked_objection_id,
    }
    return hashlib.sha256(canonical_json(material).encode("utf-8")).hexdigest()
