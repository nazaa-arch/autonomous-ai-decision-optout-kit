"""CLI entrypoint for Autonomous AI Decision-Log & UU PDP Opt-Out Kit."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from .engine import DecisionGovernanceEngine, OptOutBlockedError
from .models import (
    DecisionOutcome,
    EnforcementMode,
    ObjectionStatus,
    RiskTier,
    UUPDPArticle,
)
from .server import create_http_server
from .storage import DecisionStore

DEFAULT_DB_PATH = "decision_optout.db"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="decision-optout",
        description=(
            "Autonomous AI Decision-Log & UU PDP Opt-Out Kit "
            "(tamper-evident audit ledger + Pasal 8/9/10/11 workflows)"
        ),
    )
    parser.add_argument(
        "--db",
        default=DEFAULT_DB_PATH,
        help=f"SQLite ledger path (default: {DEFAULT_DB_PATH})",
    )
    parser.add_argument(
        "--salt",
        default="uupdp-default-salt",
        help="HMAC salt used to pseudonymize data-subject IDs",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    # log
    p_log = sub.add_parser("log", help="Log an autonomous AI agent decision")
    p_log.add_argument("--agent-id", required=True)
    p_log.add_argument("--agent-version", default="1.0.0")
    p_log.add_argument("--subject-id", required=True)
    p_log.add_argument("--purpose", required=True)
    p_log.add_argument(
        "--outcome",
        required=True,
        choices=[o.value for o in DecisionOutcome],
    )
    p_log.add_argument("--confidence", type=float, required=True)
    p_log.add_argument(
        "--risk-tier",
        default=RiskTier.MEDIUM.value,
        choices=[r.value for r in RiskTier],
    )
    p_log.add_argument("--rationale", default="")
    p_log.add_argument("--manual", action="store_true", help="Mark automated_only=False")
    p_log.add_argument("--profiling", action="store_true", help="Mark profiling_used=True")
    p_log.add_argument(
        "--mode",
        default=EnforcementMode.FALLBACK.value,
        choices=[m.value for m in EnforcementMode],
    )

    # check
    p_check = sub.add_parser(
        "check", help="Check pre-inference whether automated AI is allowed for a subject"
    )
    p_check.add_argument("--subject-id", required=True)
    p_check.add_argument("--purpose", required=True)

    # object
    p_obj = sub.add_parser(
        "object", help="Submit a UU PDP data-subject objection & opt-out ticket"
    )
    p_obj.add_argument("--subject-id", required=True)
    p_obj.add_argument("--purpose", default="*")
    p_obj.add_argument(
        "--article",
        default=UUPDPArticle.PASAL_10_AUTOMATED_DECISION_OBJECTION.value,
        choices=[a.value for a in UUPDPArticle],
    )
    p_obj.add_argument("--reason", required=True)
    p_obj.add_argument("--decision-id", default=None)
    p_obj.add_argument("--no-provisional", action="store_true")

    # resolve
    p_res = sub.add_parser("resolve", help="Resolve an open UU PDP objection ticket")
    p_res.add_argument("--ticket-id", required=True)
    p_res.add_argument("--reviewer", required=True)
    p_res.add_argument(
        "--status",
        required=True,
        choices=[
            ObjectionStatus.UPHELD_OPTED_OUT.value,
            ObjectionStatus.HUMAN_OVERRIDE_APPLIED.value,
            ObjectionStatus.REJECTED_WITH_BASIS.value,
        ],
    )
    p_res.add_argument("--notes", required=True)
    p_res.add_argument(
        "--override-outcome",
        default=None,
        choices=[o.value for o in DecisionOutcome],
    )

    # verify
    sub.add_parser("verify", help="Verify SHA-256 hash chain integrity of the ledger")

    # report
    sub.add_parser("report", help="Generate UU PDP compliance & AI governance report")

    # demo
    sub.add_parser(
        "demo",
        help="Seed sample Indonesian autonomous AI scenarios and print compliance report",
    )

    # serve
    p_srv = sub.add_parser("serve", help="Start zero-dependency HTTP REST API server")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8000)

    return parser


def run_demo(engine: DecisionGovernanceEngine) -> dict[str, object]:
    """Populate realistic scenarios illustrating UU PDP opt-out & human override."""
    d1 = engine.log_decision(
        agent_id="credit-scoring-agent",
        agent_version="2.3.1",
        subject_id="nik-3174011992050004",
        purpose="micro_credit_scoring",
        outcome=DecisionOutcome.DENIED,
        confidence=0.84,
        risk_tier=RiskTier.HIGH,
        automated_only=True,
        profiling_used=True,
        legal_or_significant_effect=True,
        input_features_summary={"debt_to_income": 0.48, "tenure_months": 14},
        rationale="Automated scoring below threshold 0.65 due to recent cashflow volatility.",
        model_metadata={"model": "xgb-credit-v2", "threshold": 0.65},
    )

    ticket = engine.submit_objection(
        subject_id="nik-3174011992050004",
        purpose="micro_credit_scoring",
        article=UUPDPArticle.PASAL_10_AUTOMATED_DECISION_OBJECTION,
        reason="Mengajukan keberatan atas keputusan kredit sepenuhnya otomatis dan meminta evaluasi analis manusia.",
        decision_id=d1.decision_id,
    )

    # Subsequent automated attempt by the agent is automatically intercepted
    d2_fallback = engine.log_decision(
        agent_id="credit-scoring-agent",
        agent_version="2.3.1",
        subject_id="nik-3174011992050004",
        purpose="micro_credit_scoring",
        outcome=DecisionOutcome.DENIED,
        confidence=0.81,
        risk_tier=RiskTier.HIGH,
        automated_only=True,
        profiling_used=True,
        rationale="Retry batch scoring run.",
    )

    resolved_ticket, override_dec = engine.resolve_objection(
        ticket_id=ticket.ticket_id,
        reviewer="dpo-analyst-sari",
        resolution_status=ObjectionStatus.HUMAN_OVERRIDE_APPLIED,
        resolution_notes="Verified seasonal UMKM revenue invoices manually; approved micro-loan.",
        human_override_outcome=DecisionOutcome.APPROVED,
    )

    engine.log_decision(
        agent_id="content-moderation-agent",
        agent_version="1.4.0",
        subject_id="user-merchant-8891",
        purpose="automated_listing_moderation",
        outcome=DecisionOutcome.FLAGGED,
        confidence=0.91,
        risk_tier=RiskTier.MEDIUM,
        automated_only=True,
        profiling_used=False,
        legal_or_significant_effect=False,
        rationale="Listing description matched restricted medical claim heuristic.",
    )

    return {
        "seeded_decisions": [
            d1.decision_id,
            d2_fallback.decision_id,
            override_dec.decision_id if override_dec else None,
        ],
        "resolved_ticket": resolved_ticket.ticket_id,
        "report": engine.generate_compliance_report().to_dict(),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    with DecisionStore(Path(args.db)) as store:
        engine = DecisionGovernanceEngine(store, subject_salt=args.salt)

        try:
            if args.command == "log":
                record = engine.log_decision(
                    agent_id=args.agent_id,
                    agent_version=args.agent_version,
                    subject_id=args.subject_id,
                    purpose=args.purpose,
                    outcome=args.outcome,
                    confidence=args.confidence,
                    risk_tier=args.risk_tier,
                    automated_only=not args.manual,
                    profiling_used=args.profiling,
                    rationale=args.rationale,
                    enforcement_mode=args.mode,
                )
                print(json.dumps(record.to_dict(), indent=2, ensure_ascii=True))
                return 0

            if args.command == "check":
                res = engine.check_agent_allowed(args.subject_id, args.purpose)
                print(json.dumps(res.to_dict(), indent=2, ensure_ascii=True))
                return 0 if res.automated_allowed else 2

            if args.command == "object":
                ticket = engine.submit_objection(
                    subject_id=args.subject_id,
                    purpose=args.purpose,
                    article=args.article,
                    reason=args.reason,
                    decision_id=args.decision_id,
                    apply_provisional_optout=not args.no_provisional,
                )
                print(json.dumps(ticket.to_dict(), indent=2, ensure_ascii=True))
                return 0

            if args.command == "resolve":
                ticket, override = engine.resolve_objection(
                    ticket_id=args.ticket_id,
                    reviewer=args.reviewer,
                    resolution_status=args.status,
                    resolution_notes=args.notes,
                    human_override_outcome=args.override_outcome,
                )
                print(
                    json.dumps(
                        {
                            "ticket": ticket.to_dict(),
                            "override_decision": override.to_dict() if override else None,
                        },
                        indent=2,
                        ensure_ascii=True,
                    )
                )
                return 0

            if args.command == "verify":
                verification = engine.verify_ledger_integrity()
                print(json.dumps(verification.to_dict(), indent=2, ensure_ascii=True))
                return 0 if verification.valid else 1

            if args.command == "report":
                report = engine.generate_compliance_report()
                print(json.dumps(report.to_dict(), indent=2, ensure_ascii=True))
                return 0

            if args.command == "demo":
                output = run_demo(engine)
                print(json.dumps(output, indent=2, ensure_ascii=True))
                return 0

            if args.command == "serve":
                server = create_http_server(engine, host=args.host, port=args.port)
                print(
                    f"Serving Autonomous AI Decision-Log & UU PDP API on "
                    f"http://{args.host}:{args.port}",
                    flush=True,
                )
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    pass
                finally:
                    server.server_close()
                return 0

        except (OptOutBlockedError, ValueError) as exc:
            print(json.dumps({"error": str(exc)}), file=sys.stderr)
            return 1

    return 1
