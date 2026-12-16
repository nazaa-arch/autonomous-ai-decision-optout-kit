"""Unit tests for cryptographic pseudonymization, hashing, and SQLite storage."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from decision_optout.engine import DecisionGovernanceEngine
from decision_optout.models import DecisionOutcome, RiskTier, UUPDPArticle
from decision_optout.security import (
    canonical_json,
    compute_record_hash,
    pseudonymize_subject,
)
from decision_optout.storage import DecisionStore


class SecurityTests(unittest.TestCase):
    def test_pseudonymize_subject_is_deterministic_and_salted(self) -> None:
        h1 = pseudonymize_subject("nik-12345", salt="salt-a")
        h2 = pseudonymize_subject("  nik-12345 ", salt="salt-a")
        h3 = pseudonymize_subject("nik-12345", salt="salt-b")

        self.assertEqual(h1, h2)
        self.assertNotEqual(h1, h3)
        self.assertTrue(h1.startswith("subj_"))
        self.assertEqual(len(h1), 37)
        self.assertNotIn("nik-12345", h1)

    def test_pseudonymize_subject_rejects_empty(self) -> None:
        with self.assertRaises(ValueError):
            pseudonymize_subject("   ")

    def test_canonical_json_and_hash_independent_of_key_order(self) -> None:
        a = {"b": 2, "a": {"y": 10, "x": 5}}
        b = {"a": {"x": 5, "y": 10}, "b": 2}
        self.assertEqual(canonical_json(a), canonical_json(b))

        h1 = compute_record_hash(
            decision_id="dec_1",
            agent_id="agent",
            agent_version="1.0",
            subject_hash="subj_123",
            purpose="credit",
            outcome="APPROVED",
            confidence=0.9,
            risk_tier="LOW",
            automated_only=True,
            profiling_used=False,
            legal_or_significant_effect=False,
            requires_human_review=False,
            input_features_summary=a,
            rationale="ok",
            model_metadata={"m": 1, "n": 2},
            created_at="2026-12-17T00:00:00+00:00",
            prev_hash="0" * 64,
            blocked_by_optout=False,
            linked_objection_id=None,
        )
        h2 = compute_record_hash(
            decision_id="dec_1",
            agent_id="agent",
            agent_version="1.0",
            subject_hash="subj_123",
            purpose="credit",
            outcome="APPROVED",
            confidence=0.9,
            risk_tier="LOW",
            automated_only=True,
            profiling_used=False,
            legal_or_significant_effect=False,
            requires_human_review=False,
            input_features_summary=b,
            rationale="ok",
            model_metadata={"n": 2, "m": 1},
            created_at="2026-12-17T00:00:00+00:00",
            prev_hash="0" * 64,
            blocked_by_optout=False,
            linked_objection_id=None,
        )
        self.assertEqual(h1, h2)


class StorageTests(unittest.TestCase):
    def test_file_persistence_and_filtering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "nested" / "ledger.db"
            with DecisionStore(db_path) as store:
                engine = DecisionGovernanceEngine(store)
                engine.log_decision(
                    agent_id="agent-a",
                    agent_version="1.0",
                    subject_id="user-1",
                    purpose="credit_scoring",
                    outcome=DecisionOutcome.DENIED,
                    confidence=0.8,
                    risk_tier=RiskTier.HIGH,
                    rationale="High risk",
                )
                engine.log_decision(
                    agent_id="agent-b",
                    agent_version="1.0",
                    subject_id="user-2",
                    purpose="content_moderation",
                    outcome=DecisionOutcome.FLAGGED,
                    confidence=0.95,
                    risk_tier=RiskTier.LOW,
                    rationale="Flagged text",
                )
                engine.register_optout(
                    subject_id="user-1",
                    purpose="*",
                    article=UUPDPArticle.PASAL_10_AUTOMATED_DECISION_OBJECTION,
                    reason="Global opt-out",
                )

            # Reopen and verify persistence
            with DecisionStore(db_path) as reopened:
                all_decs = reopened.list_decisions()
                self.assertEqual(len(all_decs), 2)
                high_only = reopened.list_decisions(risk_tier=RiskTier.HIGH)
                self.assertEqual(len(high_only), 1)
                self.assertEqual(high_only[0].purpose, "credit_scoring")

                subj_hash = pseudonymize_subject("user-1")
                matches = reopened.find_active_optouts(subj_hash, "any_other_purpose")
                self.assertEqual(len(matches), 1)
                self.assertEqual(matches[0].purpose, "*")


if __name__ == "__main__":
    unittest.main()
