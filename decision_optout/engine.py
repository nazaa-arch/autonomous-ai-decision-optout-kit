"""Core governance engine for AI decision logging and UU PDP opt-out workflows."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from .models import (
    ARTICLE_SUMMARIES,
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
    utc_now_iso,
)
from .security import GENESIS_PREV_HASH, compute_record_hash, pseudonymize_subject
from .storage import DecisionStore

DEFAULT_SLA_HOURS = 72  # 3x24 hours operational SLA aligned with UU PDP expectations


class OptOutBlockedError(PermissionError):
    """Raised in STRICT mode when an automated AI decision violates an active opt-out."""

    def __init__(self, message: str, optouts: list[OptOutPreference]) -> None:
        super().__init__(message)
        self.optouts = optouts


class DecisionGovernanceEngine:
    """Orchestrates tamper-evident AI decision logging and UU PDP data-subject rights."""

    def __init__(
        self,
        store: DecisionStore,
        *,
        subject_salt: str = "uupdp-default-salt",
        default_sla_hours: int = DEFAULT_SLA_HOURS,
    ) -> None:
        self.store = store
        self.subject_salt = subject_salt
        self.default_sla_hours = default_sla_hours

    def hash_subject(self, raw_subject_id: str) -> str:
        """Return pseudonymized identifier for a raw data-subject ID."""
        if raw_subject_id.startswith("subj_") and len(raw_subject_id) == 37:
            return raw_subject_id
        return pseudonymize_subject(raw_subject_id, salt=self.subject_salt)

    def check_agent_allowed(self, subject_id: str, purpose: str) -> PolicyCheckResult:
        """Check pre-inference whether an AI agent may make an automated decision."""
        subject_hash = self.hash_subject(subject_id)
        cleaned_purpose = purpose.strip()
        if not cleaned_purpose:
            raise ValueError("purpose must be a non-empty string")

        optouts = self.store.find_active_optouts(subject_hash, cleaned_purpose)
        if optouts:
            articles = ", ".join(sorted({opt.article.value for opt in optouts}))
            return PolicyCheckResult(
                subject_hash=subject_hash,
                purpose=cleaned_purpose,
                automated_allowed=False,
                requires_human_fallback=True,
                matching_optouts=optouts,
                advisory=(
                    f"Automated processing blocked under UU PDP ({articles}). "
                    "Route case to human-in-the-loop review."
                ),
            )
        return PolicyCheckResult(
            subject_hash=subject_hash,
            purpose=cleaned_purpose,
            automated_allowed=True,
            requires_human_fallback=False,
            matching_optouts=[],
            advisory="No active UU PDP opt-out or restriction found for this purpose.",
        )

    def log_decision(
        self,
        *,
        agent_id: str,
        agent_version: str,
        subject_id: str,
        purpose: str,
        outcome: DecisionOutcome | str,
        confidence: float,
        risk_tier: RiskTier | str = RiskTier.MEDIUM,
        automated_only: bool = True,
        profiling_used: bool = False,
        legal_or_significant_effect: bool = True,
        requires_human_review: bool = False,
        input_features_summary: dict[str, Any] | None = None,
        rationale: str = "",
        model_metadata: dict[str, Any] | None = None,
        enforcement_mode: EnforcementMode | str = EnforcementMode.FALLBACK,
        linked_objection_id: str | None = None,
        decision_id: str | None = None,
        created_at: str | None = None,
    ) -> DecisionRecord:
        """Log an autonomous AI decision into the hash-chained ledger with opt-out checks."""
        if not agent_id.strip():
            raise ValueError("agent_id must be non-empty")
        if not purpose.strip():
            raise ValueError("purpose must be non-empty")
        if not 0.0 <= float(confidence) <= 1.0:
            raise ValueError("confidence must be between 0.0 and 1.0")

        parsed_outcome = (
            outcome if isinstance(outcome, DecisionOutcome) else DecisionOutcome(outcome)
        )
        parsed_risk = (
            risk_tier if isinstance(risk_tier, RiskTier) else RiskTier(risk_tier)
        )
        parsed_mode = (
            enforcement_mode
            if isinstance(enforcement_mode, EnforcementMode)
            else EnforcementMode(enforcement_mode)
        )

        subject_hash = self.hash_subject(subject_id)
        cleaned_purpose = purpose.strip()
        active_optouts = self.store.find_active_optouts(subject_hash, cleaned_purpose)

        blocked_by_optout = False
        effective_outcome = parsed_outcome
        effective_automated_only = bool(automated_only)
        effective_human_review = bool(requires_human_review)
        effective_rationale = rationale.strip() or "No rationale provided."

        if active_optouts and effective_automated_only:
            articles = ", ".join(sorted({opt.article.value for opt in active_optouts}))
            if parsed_mode == EnforcementMode.STRICT:
                raise OptOutBlockedError(
                    f"Automated decision blocked for subject {subject_hash} under {articles}",
                    active_optouts,
                )
            blocked_by_optout = True
            effective_outcome = DecisionOutcome.OPTED_OUT_FALLBACK
            effective_automated_only = False
            effective_human_review = True
            effective_rationale = (
                f"[UU PDP OPT-OUT ENFORCED: {articles}] Automated outcome "
                f"({parsed_outcome.value}) suppressed and routed to human review. "
                f"Original rationale: {effective_rationale}"
            )

        if (
            parsed_risk in (RiskTier.HIGH, RiskTier.CRITICAL)
            and legal_or_significant_effect
            and effective_automated_only
        ):
            # High-impact automated decisions remain flagged for audit visibility
            pass

        record_id = decision_id or f"dec_{uuid.uuid4().hex[:16]}"
        timestamp = created_at or utc_now_iso()
        prev_hash = self.store.get_last_record_hash() or GENESIS_PREV_HASH
        features = dict(input_features_summary or {})
        meta = dict(model_metadata or {})

        record_hash = compute_record_hash(
            decision_id=record_id,
            agent_id=agent_id.strip(),
            agent_version=agent_version.strip() or "0.0.0",
            subject_hash=subject_hash,
            purpose=cleaned_purpose,
            outcome=effective_outcome.value,
            confidence=float(confidence),
            risk_tier=parsed_risk.value,
            automated_only=effective_automated_only,
            profiling_used=bool(profiling_used),
            legal_or_significant_effect=bool(legal_or_significant_effect),
            requires_human_review=effective_human_review,
            input_features_summary=features,
            rationale=effective_rationale,
            model_metadata=meta,
            created_at=timestamp,
            prev_hash=prev_hash,
            blocked_by_optout=blocked_by_optout,
            linked_objection_id=linked_objection_id,
        )

        record = DecisionRecord(
            decision_id=record_id,
            agent_id=agent_id.strip(),
            agent_version=agent_version.strip() or "0.0.0",
            subject_hash=subject_hash,
            purpose=cleaned_purpose,
            outcome=effective_outcome,
            confidence=round(float(confidence), 6),
            risk_tier=parsed_risk,
            automated_only=effective_automated_only,
            profiling_used=bool(profiling_used),
            legal_or_significant_effect=bool(legal_or_significant_effect),
            requires_human_review=effective_human_review,
            input_features_summary=features,
            rationale=effective_rationale,
            model_metadata=meta,
            created_at=timestamp,
            prev_hash=prev_hash,
            record_hash=record_hash,
            blocked_by_optout=blocked_by_optout,
            linked_objection_id=linked_objection_id,
        )
        return self.store.append_decision(record)

    def register_optout(
        self,
        *,
        subject_id: str,
        purpose: str = "*",
        article: UUPDPArticle | str = UUPDPArticle.PASAL_10_AUTOMATED_DECISION_OBJECTION,
        reason: str = "Data subject exercised opt-out right",
        provisional: bool = False,
        source_ticket_id: str | None = None,
    ) -> OptOutPreference:
        """Directly register an opt-out or processing restriction for a data subject."""
        subject_hash = self.hash_subject(subject_id)
        parsed_article = (
            article if isinstance(article, UUPDPArticle) else UUPDPArticle(article)
        )
        now = utc_now_iso()
        pref = OptOutPreference(
            optout_id=f"opt_{uuid.uuid4().hex[:14]}",
            subject_hash=subject_hash,
            purpose=purpose.strip() or "*",
            article=parsed_article,
            active=True,
            provisional=provisional,
            source_ticket_id=source_ticket_id,
            reason=reason.strip() or ARTICLE_SUMMARIES[parsed_article],
            created_at=now,
            updated_at=now,
        )
        return self.store.save_optout(pref)

    def submit_objection(
        self,
        *,
        subject_id: str,
        purpose: str = "*",
        article: UUPDPArticle | str = UUPDPArticle.PASAL_10_AUTOMATED_DECISION_OBJECTION,
        reason: str,
        decision_id: str | None = None,
        apply_provisional_optout: bool = True,
        sla_hours: int | None = None,
    ) -> ObjectionTicket:
        """Create a UU PDP objection ticket and optionally place a provisional hold."""
        if not reason.strip():
            raise ValueError("reason must be a non-empty string")
        if decision_id is not None and self.store.get_decision(decision_id) is None:
            raise ValueError(f"Unknown decision_id: {decision_id}")

        parsed_article = (
            article if isinstance(article, UUPDPArticle) else UUPDPArticle(article)
        )
        subject_hash = self.hash_subject(subject_id)
        now_dt = datetime.now(timezone.utc)
        hours = self.default_sla_hours if sla_hours is None else int(sla_hours)
        sla_dt = now_dt + timedelta(hours=max(1, hours))
        now_iso = now_dt.isoformat()

        ticket = ObjectionTicket(
            ticket_id=f"obj_{uuid.uuid4().hex[:14]}",
            decision_id=decision_id,
            subject_hash=subject_hash,
            purpose=purpose.strip() or "*",
            article=parsed_article,
            reason=reason.strip(),
            status=ObjectionStatus.SUBMITTED,
            sla_deadline=sla_dt.isoformat(),
            created_at=now_iso,
            updated_at=now_iso,
        )
        self.store.save_objection(ticket)

        if apply_provisional_optout:
            self.register_optout(
                subject_id=subject_hash,
                purpose=ticket.purpose,
                article=parsed_article,
                reason=f"Provisional UU PDP hold from ticket {ticket.ticket_id}: {ticket.reason}",
                provisional=True,
                source_ticket_id=ticket.ticket_id,
            )

        return ticket

    def resolve_objection(
        self,
        *,
        ticket_id: str,
        reviewer: str,
        resolution_status: ObjectionStatus | str,
        resolution_notes: str,
        human_override_outcome: DecisionOutcome | str | None = None,
        override_agent_id: str = "human-review-panel",
    ) -> tuple[ObjectionTicket, DecisionRecord | None]:
        """Resolve a UU PDP objection ticket, updating opt-out status and optional human override."""
        ticket = self.store.get_objection(ticket_id)
        if ticket is None:
            raise ValueError(f"Unknown ticket_id: {ticket_id}")
        if not reviewer.strip():
            raise ValueError("reviewer must be non-empty")
        if not resolution_notes.strip():
            raise ValueError("resolution_notes must be non-empty")

        parsed_status = (
            resolution_status
            if isinstance(resolution_status, ObjectionStatus)
            else ObjectionStatus(resolution_status)
        )
        if parsed_status in (ObjectionStatus.SUBMITTED, ObjectionStatus.UNDER_HUMAN_REVIEW):
            raise ValueError("resolution_status must be a terminal resolution state")

        parsed_override: DecisionOutcome | None = None
        if human_override_outcome is not None:
            parsed_override = (
                human_override_outcome
                if isinstance(human_override_outcome, DecisionOutcome)
                else DecisionOutcome(human_override_outcome)
            )
        if (
            parsed_status == ObjectionStatus.HUMAN_OVERRIDE_APPLIED
            and parsed_override is None
        ):
            parsed_override = DecisionOutcome.HUMAN_OVERRIDE

        now = utc_now_iso()
        ticket.status = parsed_status
        ticket.assigned_reviewer = reviewer.strip()
        ticket.resolution_notes = resolution_notes.strip()
        ticket.human_override_outcome = parsed_override
        ticket.updated_at = now
        self.store.save_objection(ticket)

        if parsed_status in (
            ObjectionStatus.UPHELD_OPTED_OUT,
            ObjectionStatus.HUMAN_OVERRIDE_APPLIED,
        ):
            updated = self.store.update_optouts_by_ticket(
                ticket.ticket_id, active=True, provisional=False, updated_at=now
            )
            if updated == 0:
                self.register_optout(
                    subject_id=ticket.subject_hash,
                    purpose=ticket.purpose,
                    article=ticket.article,
                    reason=f"Confirmed opt-out from resolved ticket {ticket.ticket_id}",
                    provisional=False,
                    source_ticket_id=ticket.ticket_id,
                )
        elif parsed_status == ObjectionStatus.REJECTED_WITH_BASIS:
            self.store.update_optouts_by_ticket(
                ticket.ticket_id, active=False, provisional=False, updated_at=now
            )

        override_record: DecisionRecord | None = None
        if parsed_override is not None:
            orig = (
                self.store.get_decision(ticket.decision_id)
                if ticket.decision_id
                else None
            )
            override_record = self.log_decision(
                agent_id=override_agent_id,
                agent_version="human-in-the-loop-1.0",
                subject_id=ticket.subject_hash,
                purpose=orig.purpose if orig else ticket.purpose,
                outcome=parsed_override,
                confidence=1.0,
                risk_tier=orig.risk_tier if orig else RiskTier.HIGH,
                automated_only=False,
                profiling_used=False,
                legal_or_significant_effect=True,
                requires_human_review=False,
                input_features_summary={
                    "original_decision_id": ticket.decision_id,
                    "reviewer": reviewer.strip(),
                    "article": ticket.article.value,
                },
                rationale=(
                    f"Human review resolution for ticket {ticket.ticket_id}: "
                    f"{resolution_notes.strip()}"
                ),
                model_metadata={"review_type": "UU_PDP_HUMAN_OVERRIDE"},
                linked_objection_id=ticket.ticket_id,
            )

        return ticket, override_record

    def verify_ledger_integrity(self) -> AuditVerificationResult:
        """Verify the SHA-256 hash chain across every stored decision record."""
        records = self.store.iter_all_decisions_ordered()
        expected_prev = GENESIS_PREV_HASH
        for idx, rec in enumerate(records):
            if rec.prev_hash != expected_prev:
                return AuditVerificationResult(
                    valid=False,
                    total_records=len(records),
                    broken_at_index=idx,
                    broken_decision_id=rec.decision_id,
                    message=(
                        f"Chain link mismatch at index {idx} ({rec.decision_id}): "
                        f"expected prev_hash={expected_prev[:12]}..., got {rec.prev_hash[:12]}..."
                    ),
                )
            recomputed = compute_record_hash(
                decision_id=rec.decision_id,
                agent_id=rec.agent_id,
                agent_version=rec.agent_version,
                subject_hash=rec.subject_hash,
                purpose=rec.purpose,
                outcome=rec.outcome.value,
                confidence=rec.confidence,
                risk_tier=rec.risk_tier.value,
                automated_only=rec.automated_only,
                profiling_used=rec.profiling_used,
                legal_or_significant_effect=rec.legal_or_significant_effect,
                requires_human_review=rec.requires_human_review,
                input_features_summary=rec.input_features_summary,
                rationale=rec.rationale,
                model_metadata=rec.model_metadata,
                created_at=rec.created_at,
                prev_hash=rec.prev_hash,
                blocked_by_optout=rec.blocked_by_optout,
                linked_objection_id=rec.linked_objection_id,
            )
            if recomputed != rec.record_hash:
                return AuditVerificationResult(
                    valid=False,
                    total_records=len(records),
                    broken_at_index=idx,
                    broken_decision_id=rec.decision_id,
                    message=(
                        f"Tampered payload detected at index {idx} ({rec.decision_id}): "
                        "record_hash mismatch."
                    ),
                )
            expected_prev = rec.record_hash

        return AuditVerificationResult(
            valid=True,
            total_records=len(records),
            message=f"Verified {len(records)} decision record(s); hash chain intact.",
        )

    def generate_compliance_report(self) -> ComplianceReport:
        """Compute UU PDP & autonomous AI governance metrics and readiness notes."""
        decisions = self.store.iter_all_decisions_ordered()
        optouts = self.store.list_optouts(active_only=True)
        objections = self.store.list_objections(limit=10000)
        integrity = self.verify_ledger_integrity()

        now_dt = datetime.now(timezone.utc)
        open_statuses = {ObjectionStatus.SUBMITTED, ObjectionStatus.UNDER_HUMAN_REVIEW}
        open_objections = [o for o in objections if o.status in open_statuses]
        overdue_count = 0
        for obj in open_objections:
            deadline = datetime.fromisoformat(obj.sla_deadline)
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=timezone.utc)
            if deadline < now_dt:
                overdue_count += 1

        article_breakdown: dict[str, int] = {}
        for obj in objections:
            key = obj.article.value
            article_breakdown[key] = article_breakdown.get(key, 0) + 1

        automated_only_count = sum(1 for d in decisions if d.automated_only)
        high_risk_count = sum(
            1 for d in decisions if d.risk_tier in (RiskTier.HIGH, RiskTier.CRITICAL)
        )
        blocked_count = sum(1 for d in decisions if d.blocked_by_optout)
        review_req_count = sum(1 for d in decisions if d.requires_human_review)
        override_count = sum(
            1
            for o in objections
            if o.status == ObjectionStatus.HUMAN_OVERRIDE_APPLIED
            or o.human_override_outcome is not None
        )

        notes: list[str] = []
        if not integrity.valid:
            notes.append(
                f"CRITICAL: Tamper-evident decision ledger integrity failed ({integrity.message})."
            )
        else:
            notes.append("OK: Tamper-evident SHA-256 decision hash chain verified.")

        if overdue_count > 0:
            notes.append(
                f"ACTION REQUIRED: {overdue_count} UU PDP objection ticket(s) exceeded 72h SLA."
            )
        elif open_objections:
            notes.append(
                f"INFO: {len(open_objections)} open UU PDP objection ticket(s) within SLA."
            )
        else:
            notes.append("OK: No pending UU PDP objection tickets.")

        if high_risk_count > 0 and automated_only_count == len(decisions):
            notes.append(
                "ADVISORY: All logged decisions are automated-only; ensure human-in-the-loop "
                "sampling and pre-deployment safety testing for HIGH/CRITICAL tier agents."
            )

        return ComplianceReport(
            generated_at=utc_now_iso(),
            total_decisions=len(decisions),
            automated_only_decisions=automated_only_count,
            high_or_critical_risk_decisions=high_risk_count,
            blocked_by_optout_count=blocked_count,
            human_review_required_count=review_req_count,
            active_optouts=len(optouts),
            total_objections=len(objections),
            open_objections=len(open_objections),
            overdue_sla_objections=overdue_count,
            human_override_count=override_count,
            ledger_integrity=integrity,
            article_breakdown=article_breakdown,
            readiness_notes=notes,
        )
