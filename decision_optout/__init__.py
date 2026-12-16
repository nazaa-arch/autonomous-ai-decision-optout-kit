"""Autonomous AI Decision-Log & UU PDP Opt-Out Kit."""

from .engine import DecisionGovernanceEngine, OptOutBlockedError
from .models import (
    AuditVerificationResult,
    ComplianceReport,
    DecisionOutcome,
    DecisionRecord,
    EnforcementMode,
    ObjectionStatus,
    ObjectionTicket,
    OptOutPreference,
    PolicyCheckResult,
    RiskTier,
    UUPDPArticle,
)
from .security import compute_record_hash, pseudonymize_subject
from .storage import DecisionStore

__all__ = [
    "AuditVerificationResult",
    "ComplianceReport",
    "DecisionGovernanceEngine",
    "DecisionOutcome",
    "DecisionRecord",
    "DecisionStore",
    "EnforcementMode",
    "ObjectionStatus",
    "ObjectionTicket",
    "OptOutBlockedError",
    "OptOutPreference",
    "PolicyCheckResult",
    "RiskTier",
    "UUPDPArticle",
    "compute_record_hash",
    "pseudonymize_subject",
]
