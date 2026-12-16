"""Data models, enums, and UU PDP regulatory mappings for AI decision governance."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


class DecisionOutcome(str, Enum):
    """Standardized outcomes for autonomous AI decisions."""

    APPROVED = "APPROVED"
    DENIED = "DENIED"
    FLAGGED = "FLAGGED"
    ESCALATED = "ESCALATED"
    DEFERRED = "DEFERRED"
    OPTED_OUT_FALLBACK = "OPTED_OUT_FALLBACK"
    HUMAN_OVERRIDE = "HUMAN_OVERRIDE"


class RiskTier(str, Enum):
    """Impact and safety risk tier aligned with autonomous AI risk profiling."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class UUPDPArticle(str, Enum):
    """Relevant UU No. 27 Tahun 2022 (UU PDP) articles for data-subject rights."""

    PASAL_8_ERASURE_STOP = "PASAL_8_ERASURE_STOP"
    PASAL_9_CONSENT_WITHDRAWAL = "PASAL_9_CONSENT_WITHDRAWAL"
    PASAL_10_AUTOMATED_DECISION_OBJECTION = "PASAL_10_AUTOMATED_DECISION_OBJECTION"
    PASAL_11_PROCESSING_RESTRICTION = "PASAL_11_PROCESSING_RESTRICTION"


ARTICLE_SUMMARIES: dict[UUPDPArticle, str] = {
    UUPDPArticle.PASAL_8_ERASURE_STOP: (
        "Hak mengakhiri pemrosesan, menghapus, dan/atau memusnahkan data pribadi."
    ),
    UUPDPArticle.PASAL_9_CONSENT_WITHDRAWAL: (
        "Hak menarik kembali persetujuan pemrosesan data pribadi."
    ),
    UUPDPArticle.PASAL_10_AUTOMATED_DECISION_OBJECTION: (
        "Hak menolak tindakan pengambilan keputusan yang hanya didasarkan pada "
        "pemrosesan secara otomatis termasuk pemrofilan."
    ),
    UUPDPArticle.PASAL_11_PROCESSING_RESTRICTION: (
        "Hak menunda atau membatasi pemrosesan data pribadi secara proporsional."
    ),
}


class ObjectionStatus(str, Enum):
    """Lifecycle states for a UU PDP data-subject objection ticket."""

    SUBMITTED = "SUBMITTED"
    UNDER_HUMAN_REVIEW = "UNDER_HUMAN_REVIEW"
    UPHELD_OPTED_OUT = "UPHELD_OPTED_OUT"
    HUMAN_OVERRIDE_APPLIED = "HUMAN_OVERRIDE_APPLIED"
    REJECTED_WITH_BASIS = "REJECTED_WITH_BASIS"


class EnforcementMode(str, Enum):
    """Behavior when an autonomous AI agent targets an opted-out data subject."""

    FALLBACK = "FALLBACK"
    STRICT = "STRICT"


@dataclass(frozen=True)
class DecisionRecord:
    """Immutable, hash-chained audit record of an AI agent decision."""

    decision_id: str
    agent_id: str
    agent_version: str
    subject_hash: str
    purpose: str
    outcome: DecisionOutcome
    confidence: float
    risk_tier: RiskTier
    automated_only: bool
    profiling_used: bool
    legal_or_significant_effect: bool
    requires_human_review: bool
    input_features_summary: dict[str, Any]
    rationale: str
    model_metadata: dict[str, Any]
    created_at: str
    prev_hash: str
    record_hash: str
    blocked_by_optout: bool = False
    linked_objection_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize record into a JSON-compatible dictionary."""
        data = asdict(self)
        data["outcome"] = self.outcome.value
        data["risk_tier"] = self.risk_tier.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DecisionRecord:
        """Reconstruct DecisionRecord from a dictionary."""
        return cls(
            decision_id=data["decision_id"],
            agent_id=data["agent_id"],
            agent_version=data["agent_version"],
            subject_hash=data["subject_hash"],
            purpose=data["purpose"],
            outcome=DecisionOutcome(data["outcome"]),
            confidence=float(data["confidence"]),
            risk_tier=RiskTier(data["risk_tier"]),
            automated_only=bool(data["automated_only"]),
            profiling_used=bool(data["profiling_used"]),
            legal_or_significant_effect=bool(data["legal_or_significant_effect"]),
            requires_human_review=bool(data["requires_human_review"]),
            input_features_summary=dict(data.get("input_features_summary", {})),
            rationale=data["rationale"],
            model_metadata=dict(data.get("model_metadata", {})),
            created_at=data["created_at"],
            prev_hash=data["prev_hash"],
            record_hash=data["record_hash"],
            blocked_by_optout=bool(data.get("blocked_by_optout", False)),
            linked_objection_id=data.get("linked_objection_id"),
        )


@dataclass
class OptOutPreference:
    """Subject-level opt-out / processing restriction entry under UU PDP."""

    optout_id: str
    subject_hash: str
    purpose: str  # "*" for global automated decision opt-out
    article: UUPDPArticle
    active: bool
    provisional: bool
    source_ticket_id: str | None
    reason: str
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["article"] = self.article.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> OptOutPreference:
        return cls(
            optout_id=data["optout_id"],
            subject_hash=data["subject_hash"],
            purpose=data["purpose"],
            article=UUPDPArticle(data["article"]),
            active=bool(data["active"]),
            provisional=bool(data["provisional"]),
            source_ticket_id=data.get("source_ticket_id"),
            reason=data["reason"],
            created_at=data["created_at"],
            updated_at=data["updated_at"],
        )


@dataclass
class ObjectionTicket:
    """Data-subject objection and human-review workflow ticket."""

    ticket_id: str
    subject_hash: str
    purpose: str
    article: UUPDPArticle
    reason: str
    status: ObjectionStatus
    sla_deadline: str
    decision_id: str | None = None
    assigned_reviewer: str | None = None
    resolution_notes: str | None = None
    human_override_outcome: DecisionOutcome | None = None
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["article"] = self.article.value
        data["status"] = self.status.value
        if self.human_override_outcome is not None:
            data["human_override_outcome"] = self.human_override_outcome.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ObjectionTicket:
        override = data.get("human_override_outcome")
        return cls(
            ticket_id=data["ticket_id"],
            subject_hash=data["subject_hash"],
            purpose=data["purpose"],
            article=UUPDPArticle(data["article"]),
            reason=data["reason"],
            status=ObjectionStatus(data["status"]),
            sla_deadline=data["sla_deadline"],
            decision_id=data.get("decision_id"),
            assigned_reviewer=data.get("assigned_reviewer"),
            resolution_notes=data.get("resolution_notes"),
            human_override_outcome=DecisionOutcome(override) if override else None,
            created_at=data["created_at"],
            updated_at=data["updated_at"],
        )


@dataclass(frozen=True)
class PolicyCheckResult:
    """Pre-inference check indicating whether autonomous AI processing is allowed."""

    subject_hash: str
    purpose: str
    automated_allowed: bool
    requires_human_fallback: bool
    matching_optouts: list[OptOutPreference]
    advisory: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "subject_hash": self.subject_hash,
            "purpose": self.purpose,
            "automated_allowed": self.automated_allowed,
            "requires_human_fallback": self.requires_human_fallback,
            "matching_optouts": [opt.to_dict() for opt in self.matching_optouts],
            "advisory": self.advisory,
        }


@dataclass(frozen=True)
class AuditVerificationResult:
    """Result of verifying the SHA-256 hash chain across the decision ledger."""

    valid: bool
    total_records: int
    broken_at_index: int | None = None
    broken_decision_id: str | None = None
    message: str = "Ledger integrity verified."

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ComplianceReport:
    """Aggregated UU PDP & autonomous AI governance readiness summary."""

    generated_at: str
    total_decisions: int
    automated_only_decisions: int
    high_or_critical_risk_decisions: int
    blocked_by_optout_count: int
    human_review_required_count: int
    active_optouts: int
    total_objections: int
    open_objections: int
    overdue_sla_objections: int
    human_override_count: int
    ledger_integrity: AuditVerificationResult
    article_breakdown: dict[str, int]
    readiness_notes: list[str]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["ledger_integrity"] = self.ledger_integrity.to_dict()
        return data
