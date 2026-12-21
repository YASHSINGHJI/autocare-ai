# AutoCare AI

**AutoCare AI** is a voice-first automotive after-sales prototype built for the [Kipps AI New Age India 2026 Hackathon](https://www.kipps.ai/hackathon/new-age-india-2026). It tracks a customer's vehicle complaint end-to-end—from conversational intake and classification through atomic service slot booking, workshop check-in, post-service confirmation, and human advisor escalation—with **FastAPI and PostgreSQL** as the system of record and **Kipps AI** powering the conversational layer and CRM projection.

---

## System Architecture

```mermaid
flowchart LR
  Customer([Customer]) <-->|Voice / WhatsApp| KippsAgent[Kipps AI Agent]
  KippsAgent -->|POST /agent/v1/*| Gateway[FastAPI Gateway]
  Advisor([Service Advisor]) -->|Staff UI / Bearer| StaffAPI[FastAPI /v1/*]
  Gateway --> Domain[Domain Services & State Machine]
  StaffAPI --> Domain
  Domain -->|Single-transaction ACID + Outbox| PG[(PostgreSQL 16)]
  PG <-->|Row-locked Outbox| CRMWorker[crm_sync Worker]
  PG <-->|Leased Outbox| FollowupWorker[followups Worker]
  CRMWorker --> KippsAdapter[integrations/kipps]
  FollowupWorker --> KippsAdapter
  KippsAdapter <-->|Api-Key HTTPS + Readback| KippsCRM[Kipps Contacts CRM]
  KippsAdapter -->|REMIND / CONFIRM| KippsWF[Kipps Workflow Templates]
  KippsWF --> Customer
  KippsAgent -.->|Native Handoff| Advisor
```

### Design Principles

- **Backend as System of Record:** FastAPI and PostgreSQL (`autocare` schema) own all vehicles, complaints, appointments, slot locks, idempotency receipts, and workflow revisions. The AI layer never mutates state directly; it submits structured observations and server-prepared proposals.
- **Two-Step Safe Execution (`prepare` → `execute`):** Voice agent mutations generate a server-built proposal (`action_token`) with an exact summary and optimistic version (`expected_version`) before any state change commits.
- **Transactional Outbox Pattern:** CRM synchronization (`CRM_SYNC`) and customer follow-ups (`REMIND`, `CONFIRM`) are enqueued atomically in the same database transaction as the state change, decoupling external Kipps API latency or outages from booking integrity.
- **Safety-First Escalation:** Any safety flag, uncertain assessment, explicit human request, or post-service issue recurrence atomically transitions the case to `ESCALATED`, suppresses automated follow-ups, and surfaces a durable handoff record in the Service Advisor queue.

### Complaint Lifecycle

```mermaid
stateDiagram-v2
  [*] --> RECEIVED: create
  RECEIVED --> CLASSIFIED: classify (clear, safe)
  RECEIVED --> ESCALATED: safety flag / uncertain
  CLASSIFIED --> BOOKED: book (atomic slot lock)
  BOOKED --> BOOKED: reschedule
  BOOKED --> IN_SERVICE: check-in (advisor)
  IN_SERVICE --> AWAITING_CONFIRMATION: complete-service (advisor)
  AWAITING_CONFIRMATION --> CLOSED: customer confirms resolved
  AWAITING_CONFIRMATION --> REOPENED: issue persists
  REOPENED --> ESCALATED: auto-escalate (unresolved_post_service)
  ESCALATED --> RECEIVED: advisor resume
  RECEIVED --> CANCELLED: withdraw
  CLASSIFIED --> CANCELLED: withdraw
  BOOKED --> CANCELLED: withdraw
  CLOSED --> [*]
  CANCELLED --> [*]
```

---

## How Kipps AI Is Integrated

AutoCare AI integrates with Kipps AI across three surfaces, isolated behind `integrations/kipps/` and `backend/api/demo_voice.py`:

### 1. Kipps Voice Agent (Controlled PIN-Authenticated Gateway)
- **Entry Point:** [`backend/agent_gateway.py`](backend/agent_gateway.py) / [`backend/api/demo_voice.py`](backend/api/demo_voice.py)
- **Function Mapping:** [`integrations/kipps/voice_function_mapping.json`](integrations/kipps/voice_function_mapping.json)
- Kipps Voice Agent calls five fixed `POST` API functions authenticated with a dedicated gateway bearer token (`AUTOCARE_DEMO_INTEGRATION_BEARER`):
  1. `/agent/v1/authenticate` — Verifies synthetic `customer_id` + `support_pin` and issues a call-local `session_token` (10-minute TTL, rate-limited).
  2. `/agent/v1/context` — Fetches the authenticated customer's owned vehicles and active complaint/version.
  3. `/agent/v1/slots` — Lists available 30-minute service slots in the configured workshop timezone (`Asia/Kolkata`).
  4. `/agent/v1/prepare` — Validates arguments (`create`, `classify`, `book`, `reschedule`, `resolution`, `cancel`, `escalate`) and returns a server-built summary + `action_token` without mutating state.
  5. `/agent/v1/execute` — Commits the prepared `action_token` with optimistic locking (`expected_version`).

### 2. Kipps Contacts CRM Projection
- **Client & Adapter:** [`integrations/kipps/client.py`](integrations/kipps/client.py), [`integrations/kipps/projection.py`](integrations/kipps/projection.py)
- **Worker:** [`backend/worker/crm_sync.py`](backend/worker/crm_sync.py)
- Uses `Authorization: Api-Key <KIPPS_API_KEY>` over HTTPS (10s socket timeout, bounded retries on reads, single-attempt writes).
- Projects `case_id`, `stage`, `summary`, and `generation` onto dedicated Kipps Contacts custom fields while preserving unrelated contact fields. Every write is verified via a fresh `GET` readback before advancing `contact_link.projected_generation` and marking the outbox job `DELIVERED`.

### 3. Outbound Follow-ups & Advisor Handoff
- **Follow-up Worker:** [`backend/worker/followups.py`](backend/worker/followups.py)
- Claims due `REMIND` (24h pre-appointment) and `CONFIRM` (post-service) jobs using `SKIP LOCKED` database leases, re-verifies consent, workflow revision, and active handoff suppression before dispatch, and escalates ambiguous/failed dispatches to the advisor queue.
- **Advisor Interface:** [`advisor_ui/`](advisor_ui/README.md) connects to `/v1/handoffs?status=PENDING` and staff lifecycle endpoints (`/check-in`, `/complete-service`, `/acknowledge`).

---

## Repository Structure

| Path | Purpose |
|---|---|
| [`backend/`](backend/README.md) | FastAPI app (`main.py`, `local.py`, `agent_gateway.py`), domain logic, persistence, and outbox workers (`crm_sync.py`, `followups.py`). |
| [`migrations/`](migrations/) | Alembic PostgreSQL 16 migrations (`0001_backend_foundation.py`, `0002_action_proposals.py`). |
| [`integrations/kipps/`](integrations/kipps/KIPPS_INTEGRATION.md) | Kipps Contacts HTTP client, CRM projection adapter, Voice Agent function schemas, and diagnostic sender-probe receiver. |
| [`advisor_ui/`](advisor_ui/README.md) | Zero-build ES module Service Advisor web UI (supports both synthetic fixture mode and live Staff API mode). |
| [`demo/`](demo/SPRINT_1_JOURNEYS.md) | English (resolved) and Hindi/Hinglish (persists & escalates) demo scripts and synthetic records. |
| [`docs/`](docs/JUDGING_CHECKLIST.md) | Hackathon judging criteria mapping and submission checklist. |
| [`tests/`](tests/TEST_REPORT.md) | Acceptance test suite and verification report. |
| [`architecture/`](architecture/adr/) | Architecture Decision Records (ADRs 0001–0005). |

---

## Quick Start & Local Verification

### Prerequisites
- Python 3.11+
- Docker Desktop (for disposable PostgreSQL 16 container)
- Node.js 20+ (for Advisor UI tests)

### 1. Start Local Backend & PostgreSQL (Windows PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r backend/requirements.txt pytest httpx
powershell -NoProfile -ExecutionPolicy RemoteSigned -File backend/start-local.ps1 -Port 8000 -CopyToken -RunTests
```

This starts a disposable `postgres:16-alpine` container, runs Alembic migrations (`upgrade head` + drift check), executes backend tests, seeds synthetic fixtures, and launches Uvicorn on `http://127.0.0.1:8000`.

Verify health and open Swagger UI:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
# Expected: {"status":"ok","database":"ok"}
Start-Process 'http://127.0.0.1:8000/docs'
```

### 2. Start the Service Advisor UI

```powershell
python -m http.server 8765 --bind 127.0.0.1 --directory advisor_ui
```

- **Fixture mode (no backend required):** `http://127.0.0.1:8765/`
- **Live Staff API mode:** `http://127.0.0.1:8765/?mode=api` (use `-CopyStaffToken` with `start-local.ps1` and paste the token into the UI).

### 3. Run the Kipps CRM Sync Worker

```powershell
# Set KIPPS_API_KEY, DATABASE_URL, and KIPPS_FIELD_* env vars privately
python -m backend.worker.crm_sync --adapter integrations.kipps.projection:create_adapter --drain
```

### 4. Run Test Suites

```powershell
# Backend & PostgreSQL integration tests (requires Docker / AUTOCARE_RUN_POSTGRES_TESTS=1)
python -m pytest -q backend tests/test_booking_checks.py tests/test_backend_flow.py tests/test_voice_session_scope.py tests/test_crm_readback_retry.py

# Kipps client, projection, and diagnostic tests
python -B -m unittest discover -s integrations/kipps -v

# Advisor UI unit tests
node --test advisor_ui/service.test.mjs
```

---

## API & Voice Gateway Endpoints

| Surface | Endpoint | Purpose |
|---|---|---|
| **Health** | `GET /health` | Liveness and PostgreSQL connectivity check. |
| **Customer API** | `POST /v1/complaints`, `POST /v1/complaints/{id}/classify`, `GET /v1/slots`, `POST /v1/complaints/{id}/book`, `POST /v1/complaints/{id}/reschedule`, `POST /v1/complaints/{id}/resolution`, `POST /v1/complaints/{id}/withdraw`, `GET /v1/complaints/{id}` | Customer-scoped complaint and appointment lifecycle (idempotent via `Idempotency-Key` + `expected_version`). |
| **Staff API** | `GET /v1/handoffs?status=PENDING`, `POST /v1/complaints/{id}/check-in`, `POST /v1/complaints/{id}/complete-service`, `POST /v1/complaints/{id}/acknowledge`, `POST /v1/complaints/{id}/reconcile-handoff`, `POST /v1/complaints/{id}/resume` | Service advisor workshop check-in, completion, and escalation management. |
| **Voice Gateway** | `POST /agent/v1/authenticate`, `POST /agent/v1/context`, `POST /agent/v1/slots`, `POST /agent/v1/prepare`, `POST /agent/v1/execute` | PIN-authenticated, two-step proposal/execution endpoints for Kipps Voice Agent. |

---

## Scope, Verification Status & Limitations

- **Verified locally & in PostgreSQL:** Full complaint state machine, concurrent slot-booking race protection, idempotency replay, optimistic locking, Voice Gateway PIN auth + `prepare`/`execute` scoping, Advisor UI (fixture and live Staff API), and Kipps Contacts `create`/`get`/`patch` + custom-field readback against the hackathon tenant.
- **Simulated / Pending live tenant capture:**
  - `backend/worker/followups.py` is implemented and tested with a simulated dispatcher; a live Kipps workflow template adapter and CLI daemon wrapper are not yet wired.
  - Live Kipps Voice Agent call-local `session_token` propagation, attributable inbound booking confirmation, and native Kipps human handoff (`handoff.native_status = UNVERIFIED`) remain pending live tenant verification.
  - All fixtures and tests use synthetic contacts and redacted artifacts—never real customer records or committed secrets.

---

## Further Documentation

- [Architecture Overview](ARCHITECTURE.md) & [Complaint State Machine](STATE_MACHINE.md)
- [API Contracts](API_CONTRACTS.md) & [Database Schema](DATABASE_SCHEMA.md)
- [Kipps Integration Contract](KIPPS_INTEGRATION_CONTRACT.md) & [Kipps Integration Guide](integrations/kipps/KIPPS_INTEGRATION.md)
- [Sprint 1 Demo Journeys](demo/SPRINT_1_JOURNEYS.md) & [Judging Checklist](docs/JUDGING_CHECKLIST.md)
- [Acceptance Test Report](tests/TEST_REPORT.md)
