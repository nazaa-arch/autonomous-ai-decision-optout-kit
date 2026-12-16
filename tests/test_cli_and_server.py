"""Integration tests for the CLI and zero-dependency HTTP REST server."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from decision_optout.cli import main as cli_main
from decision_optout.engine import DecisionGovernanceEngine
from decision_optout.server import create_http_server
from decision_optout.storage import DecisionStore


class CLITests(unittest.TestCase):
    def test_cli_full_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "cli.db")

            # 1. Log decision
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli_main(
                    [
                        "--db",
                        db,
                        "log",
                        "--agent-id",
                        "loan-bot",
                        "--subject-id",
                        "user-42",
                        "--purpose",
                        "credit_scoring",
                        "--outcome",
                        "DENIED",
                        "--confidence",
                        "0.83",
                        "--risk-tier",
                        "HIGH",
                        "--profiling",
                        "--rationale",
                        "Score below threshold.",
                    ]
                )
            self.assertEqual(code, 0)
            dec = json.loads(out.getvalue())
            dec_id = dec["decision_id"]

            # 2. Pre-check allowed before objection
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli_main(
                    [
                        "--db",
                        db,
                        "check",
                        "--subject-id",
                        "user-42",
                        "--purpose",
                        "credit_scoring",
                    ]
                )
            self.assertEqual(code, 0)
            self.assertTrue(json.loads(out.getvalue())["automated_allowed"])

            # 3. Submit objection
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli_main(
                    [
                        "--db",
                        db,
                        "object",
                        "--subject-id",
                        "user-42",
                        "--purpose",
                        "credit_scoring",
                        "--decision-id",
                        dec_id,
                        "--reason",
                        "Objecting under UU PDP Pasal 10.",
                    ]
                )
            self.assertEqual(code, 0)
            ticket_id = json.loads(out.getvalue())["ticket_id"]

            # 4. Pre-check now returns exit code 2 (blocked)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli_main(
                    [
                        "--db",
                        db,
                        "check",
                        "--subject-id",
                        "user-42",
                        "--purpose",
                        "credit_scoring",
                    ]
                )
            self.assertEqual(code, 2)
            self.assertFalse(json.loads(out.getvalue())["automated_allowed"])

            # 5. Resolve ticket
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli_main(
                    [
                        "--db",
                        db,
                        "resolve",
                        "--ticket-id",
                        ticket_id,
                        "--reviewer",
                        "dpo-naza",
                        "--status",
                        "HUMAN_OVERRIDE_APPLIED",
                        "--override-outcome",
                        "APPROVED",
                        "--notes",
                        "Manual review approved.",
                    ]
                )
            self.assertEqual(code, 0)

            # 6. Verify ledger & report
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli_main(["--db", db, "verify"])
            self.assertEqual(code, 0)
            self.assertTrue(json.loads(out.getvalue())["valid"])

            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli_main(["--db", db, "report"])
            self.assertEqual(code, 0)
            rep = json.loads(out.getvalue())
            self.assertEqual(rep["total_decisions"], 2)
            self.assertEqual(rep["human_override_count"], 1)

    def test_cli_demo_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "demo.db")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli_main(["--db", db, "demo"])
            self.assertEqual(code, 0)
            payload = json.loads(out.getvalue())
            self.assertTrue(payload["report"]["ledger_integrity"]["valid"])
            self.assertGreaterEqual(payload["report"]["total_decisions"], 3)


class HTTPServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = DecisionStore(":memory:")
        self.engine = DecisionGovernanceEngine(self.store)
        self.server = create_http_server(self.engine, host="127.0.0.1", port=0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.store.close()

    def _request(
        self, method: str, path: str, body: dict[str, object] | None = None
    ) -> tuple[int, dict[str, object]]:
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_rest_api_end_to_end(self) -> None:
        status, health = self._request("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")

        status, dec = self._request(
            "POST",
            "/v1/decisions",
            {
                "agent_id": "mod-agent",
                "subject_id": "acct-1",
                "purpose": "listing_moderation",
                "outcome": "FLAGGED",
                "confidence": 0.9,
                "risk_tier": "MEDIUM",
            },
        )
        self.assertEqual(status, 201)

        status, ticket = self._request(
            "POST",
            "/v1/objections",
            {
                "subject_id": "acct-1",
                "purpose": "listing_moderation",
                "article": "PASAL_10_AUTOMATED_DECISION_OBJECTION",
                "reason": "Requesting human review.",
                "decision_id": dec["decision_id"],
            },
        )
        self.assertEqual(status, 201)

        status, check = self._request(
            "POST",
            "/v1/policy-check",
            {"subject_id": "acct-1", "purpose": "listing_moderation"},
        )
        self.assertEqual(status, 200)
        self.assertFalse(check["automated_allowed"])

        # Strict mode blocked with HTTP 403
        status, err = self._request(
            "POST",
            "/v1/decisions",
            {
                "agent_id": "mod-agent",
                "subject_id": "acct-1",
                "purpose": "listing_moderation",
                "outcome": "DENIED",
                "confidence": 0.9,
                "enforcement_mode": "STRICT",
            },
        )
        self.assertEqual(status, 403)
        self.assertIn("blocked", str(err["error"]).lower())

        status, resolved = self._request(
            "POST",
            f"/v1/objections/{ticket['ticket_id']}/resolve",
            {
                "reviewer": "mod-supervisor",
                "resolution_status": "HUMAN_OVERRIDE_APPLIED",
                "resolution_notes": "Approved listing manually.",
                "human_override_outcome": "APPROVED",
            },
        )
        self.assertEqual(status, 200)
        self.assertIsNotNone(resolved["override_decision"])

        status, verify = self._request("GET", "/v1/ledger/verify")
        self.assertEqual(status, 200)
        self.assertTrue(verify["valid"])

        status, report = self._request("GET", "/v1/compliance-report")
        self.assertEqual(status, 200)
        self.assertEqual(report["total_decisions"], 2)


if __name__ == "__main__":
    unittest.main()
