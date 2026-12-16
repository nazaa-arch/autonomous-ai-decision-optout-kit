"""Optional FastAPI application adapter wrapping DecisionGovernanceEngine.

Run with:
    pip install ".[fastapi]"
    uvicorn decision_optout.fastapi_app:create_app --factory --reload
"""

from __future__ import annotations

import os
from typing import Any

from .engine import DecisionGovernanceEngine, OptOutBlockedError
from .models import (
    DecisionOutcome,
    EnforcementMode,
    ObjectionStatus,
    RiskTier,
    UUPDPArticle,
)
from .storage import DecisionStore


def create_app(db_path: str | None = None) -> Any:
    """Create and configure a FastAPI app instance."""
    try:
        from fastapi import FastAPI, HTTPException, Query
        from fastapi.middleware.cors import CORSMiddleware
        from pydantic import BaseModel, Field
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise RuntimeError(
            "FastAPI dependencies are not installed. Run `pip install '.[fastapi]'` "
            "or use the zero-dependency server via `python -m decision_optout serve`."
        ) from exc

    resolved_db = db_path or os.environ.get("DECISION_DB_PATH", "decision_optout.db")
    salt = os.environ.get("DECISION_SUBJECT_SALT", "uupdp-default-salt")
    store = DecisionStore(resolved_db)
    engine = DecisionGovernanceEngine(store, subject_salt=salt)

    class PolicyCheckIn(BaseModel):
        subject_id: str = Field(..., min_length=1)
        purpose: str = Field(..., min_length=1)

    class DecisionCreateIn(BaseModel):
        agent_id: str = Field(..., min_length=1)
        agent_version: str = "1.0.0"
        subject_id: str = Field(..., min_length=1)
        purpose: str = Field(..., min_length=1)
        outcome: DecisionOutcome
        confidence: float = Field(..., ge=0.0, le=1.0)
        risk_tier: RiskTier = RiskTier.MEDIUM
        automated_only: bool = True
        profiling_used: bool = False
        legal_or_significant_effect: bool = True
        requires_human_review: bool = False
        input_features_summary: dict[str, Any] = Field(default_factory=dict)
        rationale: str = ""
        model_metadata: dict[str, Any] = Field(default_factory=dict)
        enforcement_mode: EnforcementMode = EnforcementMode.FALLBACK

    class ObjectionCreateIn(BaseModel):
        subject_id: str = Field(..., min_length=1)
        purpose: str = "*"
        article: UUPDPArticle = UUPDPArticle.PASAL_10_AUTOMATED_DECISION_OBJECTION
        reason: str = Field(..., min_length=3)
        decision_id: str | None = None
        apply_provisional_optout: bool = True
        sla_hours: int | None = Field(default=None, ge=1)

    class ObjectionResolveIn(BaseModel):
        reviewer: str = Field(..., min_length=1)
        resolution_status: ObjectionStatus
        resolution_notes: str = Field(..., min_length=3)
        human_override_outcome: DecisionOutcome | None = None

    app = FastAPI(
        title="Autonomous AI Decision-Log & UU PDP Opt-Out Kit",
        version="0.1.0",
        description=(
            "Tamper-evident AI agent decision ledger with automated UU PDP "
            "(Pasal 8/9/10/11) objection & human-override workflows."
        ),
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "autonomous-ai-decision-optout-kit"}

    @app.post("/v1/policy-check")
    def policy_check(payload: PolicyCheckIn) -> dict[str, Any]:
        return engine.check_agent_allowed(payload.subject_id, payload.purpose).to_dict()

    @app.post("/v1/decisions", status_code=201)
    def log_decision(payload: DecisionCreateIn) -> dict[str, Any]:
        try:
            rec = engine.log_decision(
                agent_id=payload.agent_id,
                agent_version=payload.agent_version,
                subject_id=payload.subject_id,
                purpose=payload.purpose,
                outcome=payload.outcome,
                confidence=payload.confidence,
                risk_tier=payload.risk_tier,
                automated_only=payload.automated_only,
                profiling_used=payload.profiling_used,
                legal_or_significant_effect=payload.legal_or_significant_effect,
                requires_human_review=payload.requires_human_review,
                input_features_summary=payload.input_features_summary,
                rationale=payload.rationale,
                model_metadata=payload.model_metadata,
                enforcement_mode=payload.enforcement_mode,
            )
            return rec.to_dict()
        except OptOutBlockedError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/v1/decisions")
    def list_decisions(
        subject_id: str | None = None,
        purpose: str | None = None,
        risk_tier: RiskTier | None = None,
        limit: int = Query(default=100, ge=1, le=500),
    ) -> dict[str, Any]:
        subject_hash = engine.hash_subject(subject_id) if subject_id else None
        records = store.list_decisions(
            subject_hash=subject_hash, purpose=purpose, risk_tier=risk_tier, limit=limit
        )
        return {"items": [r.to_dict() for r in records]}

    @app.post("/v1/objections", status_code=201)
    def submit_objection(payload: ObjectionCreateIn) -> dict[str, Any]:
        try:
            ticket = engine.submit_objection(
                subject_id=payload.subject_id,
                purpose=payload.purpose,
                article=payload.article,
                reason=payload.reason,
                decision_id=payload.decision_id,
                apply_provisional_optout=payload.apply_provisional_optout,
                sla_hours=payload.sla_hours,
            )
            return ticket.to_dict()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/v1/objections")
    def list_objections(
        status: ObjectionStatus | None = None,
        limit: int = Query(default=100, ge=1, le=500),
    ) -> dict[str, Any]:
        tickets = store.list_objections(status=status, limit=limit)
        return {"items": [t.to_dict() for t in tickets]}

    @app.post("/v1/objections/{ticket_id}/resolve")
    def resolve_objection(
        ticket_id: str, payload: ObjectionResolveIn
    ) -> dict[str, Any]:
        try:
            ticket, override = engine.resolve_objection(
                ticket_id=ticket_id,
                reviewer=payload.reviewer,
                resolution_status=payload.resolution_status,
                resolution_notes=payload.resolution_notes,
                human_override_outcome=payload.human_override_outcome,
            )
            return {
                "ticket": ticket.to_dict(),
                "override_decision": override.to_dict() if override else None,
            }
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/v1/optouts")
    def list_optouts(active_only: bool = True) -> dict[str, Any]:
        return {"items": [o.to_dict() for o in store.list_optouts(active_only=active_only)]}

    @app.get("/v1/ledger/verify")
    def verify_ledger() -> dict[str, Any]:
        return engine.verify_ledger_integrity().to_dict()

    @app.get("/v1/compliance-report")
    def compliance_report() -> dict[str, Any]:
        return engine.generate_compliance_report().to_dict()

    return app
