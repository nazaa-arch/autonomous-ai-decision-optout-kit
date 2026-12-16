"""Zero-dependency HTTP REST API server for the Autonomous AI Decision-Log & UU PDP Kit."""

from __future__ import annotations

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from .engine import DecisionGovernanceEngine, OptOutBlockedError
from .models import ObjectionStatus, RiskTier


def _json_response(
    handler: BaseHTTPRequestHandler,
    status: int,
    payload: Any,
) -> None:
    body = json.dumps(payload, indent=2, ensure_ascii=True).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
    handler.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
    handler.end_headers()
    handler.wfile.write(body)


def make_request_handler(engine: DecisionGovernanceEngine) -> type[BaseHTTPRequestHandler]:
    """Create a ThreadingHTTPServer request handler bound to `engine`."""

    class DecisionApiHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_OPTIONS(self) -> None:  # noqa: N802
            _json_response(self, HTTPStatus.NO_CONTENT, {})

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length).decode("utf-8")
            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                raise ValueError("JSON request body must be an object")
            return parsed

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            query = parse_qs(parsed.query)

            try:
                if path == "/health":
                    _json_response(
                        self,
                        HTTPStatus.OK,
                        {"status": "ok", "service": "autonomous-ai-decision-optout-kit"},
                    )
                elif path == "/v1/decisions":
                    subject_id = query.get("subject_id", [None])[0]
                    subject_hash = (
                        engine.hash_subject(subject_id) if subject_id else None
                    )
                    purpose = query.get("purpose", [None])[0]
                    risk_raw = query.get("risk_tier", [None])[0]
                    risk_tier = RiskTier(risk_raw) if risk_raw else None
                    limit = int(query.get("limit", ["100"])[0])
                    records = engine.store.list_decisions(
                        subject_hash=subject_hash,
                        purpose=purpose,
                        risk_tier=risk_tier,
                        limit=limit,
                    )
                    _json_response(
                        self,
                        HTTPStatus.OK,
                        {"items": [r.to_dict() for r in records]},
                    )
                elif path == "/v1/objections":
                    status_raw = query.get("status", [None])[0]
                    status = ObjectionStatus(status_raw) if status_raw else None
                    limit = int(query.get("limit", ["100"])[0])
                    tickets = engine.store.list_objections(status=status, limit=limit)
                    _json_response(
                        self,
                        HTTPStatus.OK,
                        {"items": [t.to_dict() for t in tickets]},
                    )
                elif path == "/v1/optouts":
                    active_only = query.get("active_only", ["true"])[0].lower() != "false"
                    items = engine.store.list_optouts(active_only=active_only)
                    _json_response(
                        self,
                        HTTPStatus.OK,
                        {"items": [o.to_dict() for o in items]},
                    )
                elif path == "/v1/ledger/verify":
                    result = engine.verify_ledger_integrity()
                    _json_response(self, HTTPStatus.OK, result.to_dict())
                elif path == "/v1/compliance-report":
                    report = engine.generate_compliance_report()
                    _json_response(self, HTTPStatus.OK, report.to_dict())
                else:
                    _json_response(
                        self, HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {path}"}
                    )
            except ValueError as exc:
                _json_response(self, HTTPStatus.BAD_REQUEST, {"error": str(exc)})

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"

            try:
                body = self._read_json_body()
                if path == "/v1/policy-check":
                    res = engine.check_agent_allowed(
                        subject_id=str(body["subject_id"]),
                        purpose=str(body["purpose"]),
                    )
                    _json_response(self, HTTPStatus.OK, res.to_dict())
                elif path == "/v1/decisions":
                    rec = engine.log_decision(
                        agent_id=str(body["agent_id"]),
                        agent_version=str(body.get("agent_version", "1.0.0")),
                        subject_id=str(body["subject_id"]),
                        purpose=str(body["purpose"]),
                        outcome=str(body["outcome"]),
                        confidence=float(body["confidence"]),
                        risk_tier=str(body.get("risk_tier", "MEDIUM")),
                        automated_only=bool(body.get("automated_only", True)),
                        profiling_used=bool(body.get("profiling_used", False)),
                        legal_or_significant_effect=bool(
                            body.get("legal_or_significant_effect", True)
                        ),
                        requires_human_review=bool(
                            body.get("requires_human_review", False)
                        ),
                        input_features_summary=body.get("input_features_summary"),
                        rationale=str(body.get("rationale", "")),
                        model_metadata=body.get("model_metadata"),
                        enforcement_mode=str(body.get("enforcement_mode", "FALLBACK")),
                    )
                    _json_response(self, HTTPStatus.CREATED, rec.to_dict())
                elif path == "/v1/objections":
                    ticket = engine.submit_objection(
                        subject_id=str(body["subject_id"]),
                        purpose=str(body.get("purpose", "*")),
                        article=str(
                            body.get(
                                "article", "PASAL_10_AUTOMATED_DECISION_OBJECTION"
                            )
                        ),
                        reason=str(body["reason"]),
                        decision_id=body.get("decision_id"),
                        apply_provisional_optout=bool(
                            body.get("apply_provisional_optout", True)
                        ),
                        sla_hours=body.get("sla_hours"),
                    )
                    _json_response(self, HTTPStatus.CREATED, ticket.to_dict())
                elif path.startswith("/v1/objections/") and path.endswith("/resolve"):
                    parts = path.split("/")
                    if len(parts) != 5:
                        _json_response(
                            self, HTTPStatus.NOT_FOUND, {"error": "Invalid objection path"}
                        )
                        return
                    ticket_id = parts[3]
                    ticket, override_rec = engine.resolve_objection(
                        ticket_id=ticket_id,
                        reviewer=str(body["reviewer"]),
                        resolution_status=str(body["resolution_status"]),
                        resolution_notes=str(body["resolution_notes"]),
                        human_override_outcome=body.get("human_override_outcome"),
                    )
                    _json_response(
                        self,
                        HTTPStatus.OK,
                        {
                            "ticket": ticket.to_dict(),
                            "override_decision": override_rec.to_dict()
                            if override_rec
                            else None,
                        },
                    )
                else:
                    _json_response(
                        self, HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {path}"}
                    )
            except OptOutBlockedError as exc:
                _json_response(
                    self,
                    HTTPStatus.FORBIDDEN,
                    {
                        "error": str(exc),
                        "optouts": [opt.to_dict() for opt in exc.optouts],
                    },
                )
            except (KeyError, ValueError, json.JSONDecodeError) as exc:
                _json_response(self, HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    return DecisionApiHandler


def create_http_server(
    engine: DecisionGovernanceEngine, host: str = "127.0.0.1", port: int = 8000
) -> ThreadingHTTPServer:
    """Instantiate a ThreadingHTTPServer exposing the governance REST API."""
    handler_cls = make_request_handler(engine)
    return ThreadingHTTPServer((host, port), handler_cls)
