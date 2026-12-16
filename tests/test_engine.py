"""Unit tests for DecisionGovernanceEngine, UU PDP workflows, and tamper detection."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from decision_optout.engine import DecisionGovernanceEngine, OptOutBlockedError
from decision_optout.models import (
    DecisionOutcome,
    EnforcementMode,
    ObjectionStatus,
    RiskTier,
    UUPDPArticle,
)
from decision_optout.security import GENESIS_PREV_HASH
from decision_optout.storage import DecisionStore


class EngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = DecisionStore(":memory:")
        self.engine = DecisionGovernanceEngine(self.store, subject_salt="test-salt")

    def tearDown(self) -> None:
        self.store.close()

    def test_hash_chain_links_sequential_decisions(self) -> None:
        d1 = self.engine.log_decision(
            agent_id="hr-screener",
            agent_version="1.0.0",
            subject_id="cand-01",
            purpose="cv_screening",
            outcome=DecisionOutcome.APPROVED,
            confidence=0.92,
            risk_tier=RiskTier.MEDIUM,
            rationale="Matched required skills.",
        )
        d2 = self.engine.log_decision(
            agent_id="hr-screener",
            agent_version="1.0.0",
            subject_id="cand-02",
            purpose="cv_screening",
            outcome=DecisionOutcome.DENIED,
            confidence=0.77,
            risk_tier=RiskTier.HIGH,
            rationale="Missing certification.",
        )

        self.assertEqual(d1.prev_hash, GENESIS_PREV_HASH)
        self.assertEqual(d2.prev_hash, d1.record_hash)
        verification = self.engine.verify_ledger_integrity()
        self.assertTrue(verification.valid)
        self.assertEqual(verification.total_records, 2)

    def test_validation_errors(self) -> None:
        with self.assertRaises(ValueError):
            self.engine.log_decision(
                agent_id="",
                agent_version="1.0",
                subject_id="u1",
                purpose="p1",
                outcome=DecisionOutcome.APPROVED,
                confidence=0.5,
            )
        with self.assertRaises(ValueError):
            self.engine.log_decision(
                agent_id="a1",
                agent_version="1.0",
                subject_id="u1",
                purpose="p1",
                outcome=DecisionOutcome.APPROVED,
                confidence=1.5,
            )
        with self.assertRaises(ValueError):
            self.engine.submit_objection(
                subject_id="u1",
                purpose="p1",
                reason="   ",
            )
        with self.assertRaises(ValueError):
            self.engine.submit_objection(
                subject_id="u1",
                purpose="p1",
                reason="Invalid decision link",
                decision_id="dec_does_not_exist",
            )

    def test_objection_provisional_optout_enforces_fallback_and_strict_mode(self) -> None:
        orig = self.engine.log_decision(
            agent_id="credit-agent",
            agent_version="2.0",
            subject_id="nik-998877",
            purpose="micro_credit_scoring",
            outcome=DecisionOutcome.DENIED,
            confidence=0.88,
            risk_tier=RiskTier.HIGH,
            profiling_used=True,
            rationale="Score below cutoff.",
        )

        pre_check = self.engine.check_agent_allowed("nik-998877", "micro_credit_scoring")
        self.assertTrue(pre_check.automated_allowed)

        ticket = self.engine.submit_objection(
            subject_id="nik-998877",
            purpose="micro_credit_scoring",
            article=UUPDPArticle.PASAL_10_AUTOMATED_DECISION_OBJECTION,
            reason="Meminta tinjauan manusia sesuai Pasal 10 UU PDP.",
            decision_id=orig.decision_id,
        )
        self.assertEqual(ticket.status, ObjectionStatus.SUBMITTED)

        blocked_check = self.engine.check_agent_allowed(
            "nik-998877", "micro_credit_scoring"
        )
        self.assertFalse(blocked_check.automated_allowed)
        self.assertTrue(blocked_check.requires_human_fallback)
        self.assertEqual(len(blocked_check.matching_optouts), 1)

        # Fallback mode logs a safe OPTED_OUT_FALLBACK record instead of DENIED
        fallback_rec = self.engine.log_decision(
            agent_id="credit-agent",
            agent_version="2.0",
            subject_id="nik-998877",
            purpose="micro_credit_scoring",
            outcome=DecisionOutcome.DENIED,
            confidence=0.85,
            risk_tier=RiskTier.HIGH,
            automated_only=True,
            enforcement_mode=EnforcementMode.FALLBACK,
            rationale="Automated rerun",
        )
        self.assertTrue(fallback_rec.blocked_by_optout)
        self.assertEqual(fallback_rec.outcome, DecisionOutcome.OPTED_OUT_FALLBACK)
        self.assertFalse(fallback_rec.automated_only)
        self.assertTrue(fallback_rec.requires_human_review)

        # Strict mode raises OptOutBlockedError
        with self.assertRaises(OptOutBlockedError):
            self.engine.log_decision(
                agent_id="credit-agent",
                agent_version="2.0",
                subject_id="nik-998877",
                purpose="micro_credit_scoring",
                outcome=DecisionOutcome.DENIED,
                confidence=0.85,
                automated_only=True,
                enforcement_mode=EnforcementMode.STRICT,
            )

    def test_resolve_objection_human_override_and_rejection_paths(self) -> None:
        d1 = self.engine.log_decision(
            agent_id="fraud-agent",
            agent_version="1.1",
            subject_id="cust-55",
            purpose="fraud_block",
            outcome=DecisionOutcome.DENIED,
            confidence=0.79,
            risk_tier=RiskTier.CRITICAL,
        )
        t1 = self.engine.submit_objection(
            subject_id="cust-55",
            purpose="fraud_block",
            article=UUPDPArticle.PASAL_10_AUTOMATED_DECISION_OBJECTION,
            reason="False positive transaction block.",
            decision_id=d1.decision_id,
        )

        resolved_t1, override_rec = self.engine.resolve_objection(
            ticket_id=t1.ticket_id,
            reviewer="analyst-budi",
            resolution_status=ObjectionStatus.HUMAN_OVERRIDE_APPLIED,
            resolution_notes="Confirmed legitimate merchant invoice.",
            human_override_outcome=DecisionOutcome.APPROVED,
        )
        self.assertEqual(resolved_t1.status, ObjectionStatus.HUMAN_OVERRIDE_APPLIED)
        self.assertIsNotNone(override_rec)
        assert override_rec is not None
        self.assertEqual(override_rec.outcome, DecisionOutcome.APPROVED)
        self.assertFalse(override_rec.automated_only)
        self.assertEqual(override_rec.linked_objection_id, t1.ticket_id)

        # Opt-out remains permanently active (provisional=False) after override
        optouts = self.store.find_active_optouts(
            self.engine.hash_subject("cust-55"), "fraud_block"
        )
        self.assertEqual(len(optouts), 1)
        self.assertFalse(optouts[0].provisional)

        # Test REJECTED_WITH_BASIS deactivates provisional opt-out
        t2 = self.engine.submit_objection(
            subject_id="cust-77",
            purpose="aml_screening",
            article=UUPDPArticle.PASAL_11_PROCESSING_RESTRICTION,
            reason="Request pause on AML check.",
        )
        self.assertFalse(
            self.engine.check_agent_allowed("cust-77", "aml_screening").automated_allowed
        )
        resolved_t2, no_override = self.engine.resolve_objection(
            ticket_id=t2.ticket_id,
            reviewer="compliance-lead",
            resolution_status=ObjectionStatus.REJECTED_WITH_BASIS,
            resolution_notes="Mandatory statutory AML processing exception applies.",
        )
        self.assertEqual(resolved_t2.status, ObjectionStatus.REJECTED_WITH_BASIS)
        self.assertIsNone(no_override)
        self.assertTrue(
            self.engine.check_agent_allowed("cust-77", "aml_screening").automated_allowed
        )

    def test_resolve_objection_rejects_invalid_inputs(self) -> None:
        t = self.engine.submit_objection(
            subject_id="cust-88",
            purpose="ads_profiling",
            reason="Opt out of ad profiling.",
        )
        with self.assertRaises(ValueError):
            self.engine.resolve_objection(
                ticket_id="missing",
                reviewer="rev",
                resolution_status=ObjectionStatus.UPHELD_OPTED_OUT,
                resolution_notes="ok",
            )
        with self.assertRaises(ValueError):
            self.engine.resolve_objection(
                ticket_id=t.ticket_id,
                reviewer="rev",
                resolution_status=ObjectionStatus.SUBMITTED,
                resolution_notes="not terminal",
            )

    def test_tamper_detection_catches_modified_record(self) -> None:
        self.engine.log_decision(
            agent_id="agent-1",
            agent_version="1.0",
            subject_id="subj-1",
            purpose="credit",
            outcome=DecisionOutcome.APPROVED,
            confidence=0.91,
        )
        d2 = self.engine.log_decision(
            agent_id="agent-1",
            agent_version="1.0",
            subject_id="subj-2",
            purpose="credit",
            outcome=DecisionOutcome.DENIED,
            confidence=0.87,
        )

        # Directly tamper with SQLite row behind the engine's back
        with self.store._conn:  # noqa: SLF001
            self.store._conn.execute(  # noqa: SLF001
                "UPDATE decisions SET outcome = 'APPROVED' WHERE decision_id = ?",
                (d2.decision_id,),
            )

        res = self.engine.verify_ledger_integrity()
        self.assertFalse(res.valid)
        self.assertEqual(res.broken_at_index, 1)
        self.assertEqual(res.broken_decision_id, d2.decision_id)

    def test_compliance_report_detects_overdue_sla(self) -> None:
        self.engine.log_decision(
            agent_id="agent-x",
            agent_version="1.0",
            subject_id="subj-x",
            purpose="credit",
            outcome=DecisionOutcome.DENIED,
            confidence=0.8,
            risk_tier=RiskTier.CRITICAL,
        )
        t = self.engine.submit_objection(
            subject_id="subj-x",
            purpose="credit",
            article=UUPDPArticle.PASAL_8_ERASURE_STOP,
            reason="Delete personal data.",
        )
        past_deadline = (datetime.now(timezone.utc) - timedelta(hours=5)).isoformat()
        with self.store._conn:  # noqa: SLF001
            self.store._conn.execute(  # noqa: SLF001
                "UPDATE objections SET sla_deadline = ? WHERE ticket_id = ?",
                (past_deadline, t.ticket_id),
            )

        report = self.engine.generate_compliance_report()
        self.assertEqual(report.total_decisions, 1)
        self.assertEqual(report.high_or_critical_risk_decisions, 1)
        self.assertEqual(report.open_objections, 1)
        self.assertEqual(report.overdue_sla_objections, 1)
        self.assertTrue(
            any("exceeded 72h SLA" in note for note in report.readiness_notes)
        )


if __name__ == "__main__":
    unittest.main()
