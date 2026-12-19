# Autonomous AI Decision-Log & UU PDP Opt-Out Kit

[![CI](https://github.com/nazaa-arch/autonomous-ai-decision-optout-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/nazaa-arch/autonomous-ai-decision-optout-kit/actions/workflows/ci.yml) ![Update](https://img.shields.io/badge/label-update%20%7C%202026--12--19-2ea44f) ![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)

A ready-to-use **Python + FastAPI + Next.js** starter kit for logging autonomous AI agent decisions in a tamper-evident audit ledger and enforcing **UU No. 27 Tahun 2022 (UU PDP)** data-subject objection & opt-out rights (Pasal 8, 9, 10, and 11).

Designed to help engineering and compliance teams address autonomous AI testing and accountability gaps—ensuring every automated decision is cryptographically traceable and every data-subject opt-out immediately halts purely automated decision-making in favor of human review.

---

## Key Features

- **Zero-Dependency Core Engine (Python Stdlib Only)**: Runs and passes all tests with SQLite (`sqlite3`), `hashlib`, `hmac`, `http.server`, and `argparse`—zero external `pip` installs required for core operation.
- **Tamper-Evident SHA-256 Decision Ledger**: Each AI decision record links via `prev_hash -> record_hash`, enabling immediate detection of retrospective log tampering (`verify_ledger_integrity()`).
- **Privacy-Preserving Subject Pseudonymization**: Raw subject identifiers (e.g., NIK, email, user ID) are hashed with HMAC-SHA256 (`subj_<digest>`) before persistence.
- **Automated UU PDP Opt-Out & Objection Workflows**:
  - **Pasal 10**: Objection to purely automated decision-making & profiling.
  - **Pasal 8 / 9 / 11**: Erasure/stop processing, consent withdrawal, and processing restriction.
  - **Provisional Hold & 72-Hour (3x24h) SLA Tracking**: Submitting an objection immediately activates a provisional opt-out hold while routing the case to human review.
  - **Pre-Inference Guard (`check_agent_allowed`) & Runtime Enforcement**: Agents can check permissions before inference, and `log_decision` enforces either `FALLBACK` (`OPTED_OUT_FALLBACK` + `requires_human_review=True`) or `STRICT` (`OptOutBlockedError`).
- **Dual REST API Surface**:
  - Built-in zero-dependency HTTP server (`python -m decision_optout serve`)
  - Optional FastAPI + Pydantic adapter (`decision_optout/fastapi_app.py`)
- **Next.js + TypeScript Governance Console**: Interactive dashboard (`src/app/page.tsx`) for pre-inference checks, submitting UU PDP objections, resolving tickets with human overrides, and inspecting hash-chain integrity.

---

## Architecture

```text
autonomous-ai-decision-optout-kit/
├── decision_optout/          # Zero-dependency Python core package
│   ├── __init__.py
│   ├── __main__.py           # `python -m decision_optout` entrypoint
│   ├── models.py             # DecisionRecord, OptOutPreference, ObjectionTicket, UU PDP enums
│   ├── security.py           # HMAC-SHA256 pseudonymization & SHA-256 hash-chain hashing
│   ├── storage.py            # SQLite append-order ledger & opt-out/objection store
│   ├── engine.py             # DecisionGovernanceEngine (logging, opt-out guard, SLA, report)
│   ├── server.py             # Zero-dependency ThreadingHTTPServer REST API
│   ├── cli.py                # CLI commands: log, check, object, resolve, verify, report, demo, serve
│   └── fastapi_app.py        # Optional FastAPI + Pydantic app factory
├── src/                      # Next.js App Router + TypeScript console
│   ├── app/
│   │   ├── layout.tsx
│   │   ├── globals.css
│   │   └── page.tsx          # Interactive compliance & objection dashboard
│   └── lib/
│       ├── types.ts          # TypeScript interfaces mirroring Python models
│       └── uupdpWorkflow.ts  # UU PDP Pasal metadata, SLA helpers & API client
├── tests/                    # Python unittest suite (stdlib only)
│   ├── test_engine.py
│   ├── test_cli_and_server.py
│   └── test_security_and_storage.py
├── package.json
├── tsconfig.json
├── next.config.mjs
├── pyproject.toml
├── LICENSE
└── README.md
```

---

## Installation & Quick Start

### 1. Run Core CLI & Demo (Zero `pip` Installs Required)

Requires **Python 3.10+**.

```bash
# Seed realistic Indonesian autonomous AI scenarios (credit scoring + moderation + UU PDP override)
python -m decision_optout --db ./demo.db demo

# Verify tamper-evident SHA-256 hash chain
python -m decision_optout --db ./demo.db verify

# Generate UU PDP compliance report
python -m decision_optout --db ./demo.db report
```

### 2. Concrete CLI Workflow Example

```bash
# 1. Log an autonomous AI credit decision
python -m decision_optout --db ./ledger.db log \
  --agent-id credit-scoring-agent \
  --subject-id nik-3174011992050004 \
  --purpose micro_credit_scoring \
  --outcome DENIED \
  --confidence 0.86 \
  --risk-tier HIGH \
  --profiling \
  --rationale "Cashflow volatility exceeded automated threshold."

# 2. Data subject files a UU PDP Pasal 10 objection (activates provisional opt-out hold)
python -m decision_optout --db ./ledger.db object \
  --subject-id nik-3174011992050004 \
  --purpose micro_credit_scoring \
  --article PASAL_10_AUTOMATED_DECISION_OBJECTION \
  --reason "Requesting human analyst review under UU PDP Pasal 10."

# 3. Agent performs pre-inference opt-out check (exits with code 2 when blocked)
python -m decision_optout --db ./ledger.db check \
  --subject-id nik-3174011992050004 \
  --purpose micro_credit_scoring

# 4. Human reviewer resolves the ticket with a manual override
python -m decision_optout --db ./ledger.db resolve \
  --ticket-id <TICKET_ID> \
  --reviewer dpo-analyst-sari \
  --status HUMAN_OVERRIDE_APPLIED \
  --override-outcome APPROVED \
  --notes "Manual UMKM invoice review passed."
```

### 3. Run the REST API Server

**Option A — Zero-dependency Python HTTP server:**
```bash
python -m decision_optout --db ./demo.db serve --host 127.0.0.1 --port 8000
```

**Option B — Optional FastAPI + Uvicorn server:**
```bash
pip install ".[fastapi]"
uvicorn decision_optout.fastapi_app:create_app --factory --reload --port 8000
```

### 4. Run the Next.js Governance Dashboard

```bash
npm install
npm run dev
```

Open `http://localhost:3000`. By default the dashboard connects to `http://127.0.0.1:8000` (override via `NEXT_PUBLIC_API_URL`).

---

## Python SDK Usage

```python
from decision_optout import (
    DecisionGovernanceEngine,
    DecisionOutcome,
    DecisionStore,
    RiskTier,
    UUPDPArticle,
)

with DecisionStore("governance.db") as store:
    engine = DecisionGovernanceEngine(store, subject_salt="prod-secret-salt")

    # Pre-inference guard
    check = engine.check_agent_allowed("user-123", "loan_underwriting")
    if check.automated_allowed:
        record = engine.log_decision(
            agent_id="loan-agent-v1",
            agent_version="1.2.0",
            subject_id="user-123",
            purpose="loan_underwriting",
            outcome=DecisionOutcome.DENIED,
            confidence=0.82,
            risk_tier=RiskTier.HIGH,
            profiling_used=True,
            rationale="Automated DTI threshold exceeded.",
        )

    # Submit UU PDP Pasal 10 objection
    ticket = engine.submit_objection(
        subject_id="user-123",
        purpose="loan_underwriting",
        article=UUPDPArticle.PASAL_10_AUTOMATED_DECISION_OBJECTION,
        reason="Requesting human review of automated credit decision.",
    )

    # Verify ledger integrity
    assert engine.verify_ledger_integrity().valid
```

---

## Running Tests

```bash
python -m unittest discover -s tests -v
```

---

## License

MIT License — Copyright (c) 2026 Muhammad Naza Firmansyah. See [LICENSE](LICENSE).
