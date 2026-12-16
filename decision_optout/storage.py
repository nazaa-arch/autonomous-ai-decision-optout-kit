"""SQLite persistence layer for decision logs, opt-out policies, and UU PDP objections."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .models import (
    DecisionOutcome,
    DecisionRecord,
    ObjectionStatus,
    ObjectionTicket,
    OptOutPreference,
    RiskTier,
    UUPDPArticle,
)


class DecisionStore:
    """Zero-dependency SQLite store for AI decision logs and UU PDP workflows."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS decisions (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    decision_id TEXT UNIQUE NOT NULL,
                    agent_id TEXT NOT NULL,
                    agent_version TEXT NOT NULL,
                    subject_hash TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    risk_tier TEXT NOT NULL,
                    automated_only INTEGER NOT NULL,
                    profiling_used INTEGER NOT NULL,
                    legal_or_significant_effect INTEGER NOT NULL,
                    requires_human_review INTEGER NOT NULL,
                    input_features_summary TEXT NOT NULL,
                    rationale TEXT NOT NULL,
                    model_metadata TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    record_hash TEXT NOT NULL,
                    blocked_by_optout INTEGER NOT NULL DEFAULT 0,
                    linked_objection_id TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_decisions_subject
                    ON decisions(subject_hash);
                CREATE INDEX IF NOT EXISTS idx_decisions_purpose
                    ON decisions(purpose);

                CREATE TABLE IF NOT EXISTS opt_out_policies (
                    optout_id TEXT PRIMARY KEY,
                    subject_hash TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    article TEXT NOT NULL,
                    active INTEGER NOT NULL,
                    provisional INTEGER NOT NULL,
                    source_ticket_id TEXT,
                    reason TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_optouts_subject_active
                    ON opt_out_policies(subject_hash, active);

                CREATE TABLE IF NOT EXISTS objections (
                    ticket_id TEXT PRIMARY KEY,
                    decision_id TEXT,
                    subject_hash TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    article TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    status TEXT NOT NULL,
                    sla_deadline TEXT NOT NULL,
                    assigned_reviewer TEXT,
                    resolution_notes TEXT,
                    human_override_outcome TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_objections_status
                    ON objections(status);
                CREATE INDEX IF NOT EXISTS idx_objections_subject
                    ON objections(subject_hash);
                """
            )

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._conn.close()

    def __enter__(self) -> DecisionStore:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Decision Ledger operations
    # ------------------------------------------------------------------

    def get_last_record_hash(self) -> str | None:
        """Return the record_hash of the most recently appended decision, if any."""
        row = self._conn.execute(
            "SELECT record_hash FROM decisions ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        return str(row["record_hash"]) if row else None

    def append_decision(self, record: DecisionRecord) -> DecisionRecord:
        """Insert a new immutable decision record into the ledger."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO decisions (
                    decision_id, agent_id, agent_version, subject_hash, purpose,
                    outcome, confidence, risk_tier, automated_only, profiling_used,
                    legal_or_significant_effect, requires_human_review,
                    input_features_summary, rationale, model_metadata,
                    created_at, prev_hash, record_hash, blocked_by_optout,
                    linked_objection_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.decision_id,
                    record.agent_id,
                    record.agent_version,
                    record.subject_hash,
                    record.purpose,
                    record.outcome.value,
                    record.confidence,
                    record.risk_tier.value,
                    int(record.automated_only),
                    int(record.profiling_used),
                    int(record.legal_or_significant_effect),
                    int(record.requires_human_review),
                    json.dumps(record.input_features_summary, ensure_ascii=True),
                    record.rationale,
                    json.dumps(record.model_metadata, ensure_ascii=True),
                    record.created_at,
                    record.prev_hash,
                    record.record_hash,
                    int(record.blocked_by_optout),
                    record.linked_objection_id,
                ),
            )
        return record

    def get_decision(self, decision_id: str) -> DecisionRecord | None:
        """Fetch a single decision record by ID."""
        row = self._conn.execute(
            "SELECT * FROM decisions WHERE decision_id = ?", (decision_id,)
        ).fetchone()
        return self._row_to_decision(row) if row else None

    def list_decisions(
        self,
        *,
        subject_hash: str | None = None,
        purpose: str | None = None,
        risk_tier: RiskTier | None = None,
        limit: int = 100,
        ascending: bool = False,
    ) -> list[DecisionRecord]:
        """List decision records with optional filters."""
        clauses: list[str] = []
        params: list[Any] = []
        if subject_hash:
            clauses.append("subject_hash = ?")
            params.append(subject_hash)
        if purpose:
            clauses.append("purpose = ?")
            params.append(purpose)
        if risk_tier:
            clauses.append("risk_tier = ?")
            params.append(risk_tier.value)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        order_sql = "ASC" if ascending else "DESC"
        params.append(max(1, limit))

        rows = self._conn.execute(
            f"SELECT * FROM decisions {where_sql} ORDER BY seq {order_sql} LIMIT ?",
            params,
        ).fetchall()
        return [self._row_to_decision(row) for row in rows]

    def iter_all_decisions_ordered(self) -> list[DecisionRecord]:
        """Return every decision record in strict append order for hash-chain verification."""
        rows = self._conn.execute("SELECT * FROM decisions ORDER BY seq ASC").fetchall()
        return [self._row_to_decision(row) for row in rows]

    # ------------------------------------------------------------------
    # Opt-Out Registry operations
    # ------------------------------------------------------------------

    def save_optout(self, optout: OptOutPreference) -> OptOutPreference:
        """Insert or update an opt-out preference."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO opt_out_policies (
                    optout_id, subject_hash, purpose, article, active,
                    provisional, source_ticket_id, reason, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(optout_id) DO UPDATE SET
                    active = excluded.active,
                    provisional = excluded.provisional,
                    reason = excluded.reason,
                    updated_at = excluded.updated_at
                """,
                (
                    optout.optout_id,
                    optout.subject_hash,
                    optout.purpose,
                    optout.article.value,
                    int(optout.active),
                    int(optout.provisional),
                    optout.source_ticket_id,
                    optout.reason,
                    optout.created_at,
                    optout.updated_at,
                ),
            )
        return optout

    def find_active_optouts(
        self, subject_hash: str, purpose: str | None = None
    ) -> list[OptOutPreference]:
        """Find active opt-out rules matching subject_hash and purpose (or global '*')."""
        if purpose is None:
            rows = self._conn.execute(
                """
                SELECT * FROM opt_out_policies
                WHERE subject_hash = ? AND active = 1
                ORDER BY created_at DESC
                """,
                (subject_hash,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT * FROM opt_out_policies
                WHERE subject_hash = ? AND active = 1 AND (purpose = ? OR purpose = '*')
                ORDER BY created_at DESC
                """,
                (subject_hash, purpose),
            ).fetchall()
        return [self._row_to_optout(row) for row in rows]

    def list_optouts(self, active_only: bool = True) -> list[OptOutPreference]:
        """List opt-out preferences."""
        if active_only:
            rows = self._conn.execute(
                "SELECT * FROM opt_out_policies WHERE active = 1 ORDER BY updated_at DESC"
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM opt_out_policies ORDER BY updated_at DESC"
            ).fetchall()
        return [self._row_to_optout(row) for row in rows]

    def update_optouts_by_ticket(
        self,
        ticket_id: str,
        *,
        active: bool,
        provisional: bool,
        updated_at: str,
    ) -> int:
        """Update opt-out policies linked to a given objection ticket."""
        with self._conn:
            cursor = self._conn.execute(
                """
                UPDATE opt_out_policies
                SET active = ?, provisional = ?, updated_at = ?
                WHERE source_ticket_id = ?
                """,
                (int(active), int(provisional), updated_at, ticket_id),
            )
        return cursor.rowcount

    # ------------------------------------------------------------------
    # Objection Workflow operations
    # ------------------------------------------------------------------

    def save_objection(self, ticket: ObjectionTicket) -> ObjectionTicket:
        """Insert or update an objection ticket."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO objections (
                    ticket_id, decision_id, subject_hash, purpose, article, reason,
                    status, sla_deadline, assigned_reviewer, resolution_notes,
                    human_override_outcome, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ticket_id) DO UPDATE SET
                    status = excluded.status,
                    assigned_reviewer = excluded.assigned_reviewer,
                    resolution_notes = excluded.resolution_notes,
                    human_override_outcome = excluded.human_override_outcome,
                    updated_at = excluded.updated_at
                """,
                (
                    ticket.ticket_id,
                    ticket.decision_id,
                    ticket.subject_hash,
                    ticket.purpose,
                    ticket.article.value,
                    ticket.reason,
                    ticket.status.value,
                    ticket.sla_deadline,
                    ticket.assigned_reviewer,
                    ticket.resolution_notes,
                    ticket.human_override_outcome.value
                    if ticket.human_override_outcome
                    else None,
                    ticket.created_at,
                    ticket.updated_at,
                ),
            )
        return ticket

    def get_objection(self, ticket_id: str) -> ObjectionTicket | None:
        """Fetch an objection ticket by ID."""
        row = self._conn.execute(
            "SELECT * FROM objections WHERE ticket_id = ?", (ticket_id,)
        ).fetchone()
        return self._row_to_objection(row) if row else None

    def list_objections(
        self,
        *,
        status: ObjectionStatus | None = None,
        subject_hash: str | None = None,
        limit: int = 100,
    ) -> list[ObjectionTicket]:
        """List objection tickets with optional filters."""
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status.value)
        if subject_hash:
            clauses.append("subject_hash = ?")
            params.append(subject_hash)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, limit))

        rows = self._conn.execute(
            f"SELECT * FROM objections {where_sql} ORDER BY created_at DESC LIMIT ?",
            params,
        ).fetchall()
        return [self._row_to_objection(row) for row in rows]

    # ------------------------------------------------------------------
    # Row Mappers
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_decision(row: sqlite3.Row) -> DecisionRecord:
        return DecisionRecord(
            decision_id=row["decision_id"],
            agent_id=row["agent_id"],
            agent_version=row["agent_version"],
            subject_hash=row["subject_hash"],
            purpose=row["purpose"],
            outcome=DecisionOutcome(row["outcome"]),
            confidence=float(row["confidence"]),
            risk_tier=RiskTier(row["risk_tier"]),
            automated_only=bool(row["automated_only"]),
            profiling_used=bool(row["profiling_used"]),
            legal_or_significant_effect=bool(row["legal_or_significant_effect"]),
            requires_human_review=bool(row["requires_human_review"]),
            input_features_summary=json.loads(row["input_features_summary"]),
            rationale=row["rationale"],
            model_metadata=json.loads(row["model_metadata"]),
            created_at=row["created_at"],
            prev_hash=row["prev_hash"],
            record_hash=row["record_hash"],
            blocked_by_optout=bool(row["blocked_by_optout"]),
            linked_objection_id=row["linked_objection_id"],
        )

    @staticmethod
    def _row_to_optout(row: sqlite3.Row) -> OptOutPreference:
        return OptOutPreference(
            optout_id=row["optout_id"],
            subject_hash=row["subject_hash"],
            purpose=row["purpose"],
            article=UUPDPArticle(row["article"]),
            active=bool(row["active"]),
            provisional=bool(row["provisional"]),
            source_ticket_id=row["source_ticket_id"],
            reason=row["reason"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_objection(row: sqlite3.Row) -> ObjectionTicket:
        override_raw = row["human_override_outcome"]
        return ObjectionTicket(
            ticket_id=row["ticket_id"],
            decision_id=row["decision_id"],
            subject_hash=row["subject_hash"],
            purpose=row["purpose"],
            article=UUPDPArticle(row["article"]),
            reason=row["reason"],
            status=ObjectionStatus(row["status"]),
            sla_deadline=row["sla_deadline"],
            assigned_reviewer=row["assigned_reviewer"],
            resolution_notes=row["resolution_notes"],
            human_override_outcome=DecisionOutcome(override_raw)
            if override_raw
            else None,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
