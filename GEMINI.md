# AutoCare AI — Repository Status & Handoff (`GEMINI.md`)

> **Snapshot date:** 2026-12-18  
> **Current checked-out branch:** `main` (`0640a53` — *Merge branch 'test/quality'*)  
> **Important Git state:** All six feature/architecture/test branches (`arch/voice-channel`, `arch/demo-pin`, `feat/backend`, `feat/kipps`, `feat/advisor-demo`, `test/quality`) are now merged into local `main` (unpushed to `origin/main`). Seven sibling worktrees remain registered in `.git/worktrees/` (`autocare-atlas`, `autocare-atlas-demo-pin`, `autocare-atlas-voice`, `autocare-forge`, `autocare-nexus`, `autocare-pixel`, `autocare-sentinel`) and still exist on disk. `FORGE-3a33215-Walkthrough.md` and `GEMINI.md` are currently untracked on `main`.

---

## 1. Tech Stack & Entry Points

### Tech Stack
- **Backend API & Workers:** Python, FastAPI (`>=0.115,<1`), Uvicorn (`>=0.34,<1`), SQLAlchemy (`>=2.0,<2.2`), Alembic (`>=1.14,<2`), `psycopg[binary]` (`>=3.2,<4`), `tzdata` (see `feat/backend:backend/requirements.txt`).
- **Database:** PostgreSQL 16 (configured via `DATABASE_URL`; local dev/tests use disposable `postgres:16-alpine` Docker containers).
- **Kipps Integration:** Python standard library (`urllib`/HTTPS) in `integrations/kipps/client.py`, plus FastAPI diagnostic receiver in `integrations/kipps/diagnostic.py`.
- **Advisor UI:** Zero-build static ES modules (`HTML`, `CSS`, `.mjs`), served via `python -m http.server`, tested with Node.js built-in test runner (`node --test`).
- **Testing:** `pytest` + `httpx` (backend/PostgreSQL tests), Python `unittest` (Kipps & Sentinel acceptance harness), `node --test` (Advisor UI).

### Entry Points
| Component | Branch | Entry Point | Purpose |
|---|---|---|---|
| **Production / Deployed API** | `feat/backend` | `backend/main.py` (`create_app` / `app`) | FastAPI app; requires `DATABASE_URL` and a `bind_principal` callback for customer/staff routes. Exposes `/health`, `/v1/*`, and `/agent/v1/*`. |
| **Local Demo & Staff API** | `feat/backend` | `backend/local.py` (`create_local_app`) | Loopback-only (`127.0.0.1` / `::1`) FastAPI app with bearer tokens (`AUTOCARE_LOCAL_TOKEN`, `AUTOCARE_LOCAL_SECOND_TOKEN`, `AUTOCARE_LOCAL_STAFF_TOKEN`) and CORS for `http://127.0.0.1:8765`. |
| **Voice Demo Agent Gateway** | `feat/backend` | `backend/agent_gateway.py` (`create_gateway`) | Agent-only FastAPI app (`agent_only=True`, OpenAPI disabled) exposing `/agent/v1/*` with PIN-based session auth (`DemoAuth`). |
| **Local Dev Launcher** | `feat/backend` | `backend/start-local.ps1` | Starts disposable PostgreSQL 16 container, runs Alembic migrations, seeds fixtures, optionally runs `pytest`, and launches Uvicorn on port `8000`. |
| **Database Migrations** | `feat/backend` | `migrations/alembic.ini` (`alembic upgrade head`) | Applies `0001_backend_foundation.py` and `0002_action_proposals.py`. |
| **Synthetic Fixtures & PIN CLI** | `feat/backend` | `python -m backend.persistence.fixtures` / `python -m backend.provision_demo_pin` | Seeds synthetic contacts, vehicles, slots; generates salted PIN hash fixtures for voice demo. |
| **CRM Sync Outbox Worker** | `feat/backend` | `python -m backend.worker.crm_sync --adapter integrations.kipps.projection:create_adapter [--drain]` | Syncs PostgreSQL complaint state to Kipps Contacts custom fields with readback verification. |
| **Follow-up Outbox Worker** | `feat/backend` | `backend/worker/followups.py` (`run_once(engine, worker, lookup, send)`) | Processes one due `REMIND` or `CONFIRM` outbox job per call (library entry point; no CLI/daemon wrapper yet). |
| **Kipps Diagnostic & Smoke** | `feat/kipps` | `integrations/kipps/diagnostic.py` / `python -m integrations.kipps.smoke` | Isolated webhook receiver for sender-binding probes; live Contacts API smoke check. |
| **Advisor UI** | `feat/advisor-demo` | `python -m http.server 8765 --bind 127.0.0.1 --directory advisor_ui` | Local service desk (`?mode=api` connects to `http://127.0.0.1:8000`; default uses synthetic fixtures). |

---

## 2. Completed Features & Working Modules (with File Paths)

> Note: Files below reside on their respective owner branches (not yet merged into `main`).

### Architecture & Contracts (`main`, `arch/voice-channel`, `arch/demo-pin`)
- **Core Contracts (`main`):** `ARCHITECTURE.md`, `API_CONTRACTS.md`, `DATABASE_SCHEMA.md`, `STATE_MACHINE.md`, `KIPPS_INTEGRATION_CONTRACT.md`, `DIRECTORY_OWNERSHIP.md`, `AGENTS.md`, `TASKS.md`, `architecture/adr/0001-runtime-and-authority.md` through `0003-agent-boundary.md`.
- **Voice Channel & PIN Auth ADRs:**
  - `arch/voice-channel:architecture/adr/0004-voice-channel.md` — Voice channel transport contract.
  - `arch/demo-pin:architecture/adr/0005-demo-voice-authentication.md` & `arch/demo-pin:API_CONTRACTS.md` — Approved synthetic customer support-PIN auth contract.

### Backend & Migrations (`feat/backend` — latest `65c6684`)
- **Persistence & Migrations:**
  - `migrations/versions/0001_backend_foundation.py` — Tables: `command_receipt`, `contact_link`, `slot`, `vehicle`, `complaint`, `appointment`, `case_event`, `handoff`, `outbox_job`.
  - `migrations/versions/0002_action_proposals.py` — Action proposal persistence for two-step `prepare`/`execute`.
  - `backend/persistence/models.py`, `backend/persistence/database.py`, `backend/persistence/case_lock.py`, `backend/persistence/fixtures.py`.
- **Domain Logic:**
  - `backend/domain/complaints.py`, `backend/domain/rules.py`, `backend/domain/staff.py`, `backend/domain/proposals.py`, `backend/domain/demo_auth.py`, `backend/domain/errors.py`.
  - Covers: complaint intake (`RECEIVED`), classification (`CLASSIFIED` / auto-`ESCALATED` on safety flag or uncertainty), atomic slot booking (`BOOKED`), atomic rescheduling/replacement, check-in, service completion (`AWAITING_CONFIRMATION`), customer resolution/withdrawal, advisor acknowledgement/reconcile/resume, and idempotency receipts.
- **HTTP API & Voice Auth Gateway:**
  - `backend/api/routes.py`, `backend/api/auth.py`, `backend/api/schemas.py` — Full `/v1/*` customer & staff endpoints.
  - `backend/api/demo_voice.py` — `/agent/v1/authenticate`, `/agent/v1/context`, `/agent/v1/slots`, `/agent/v1/prepare`, `/agent/v1/execute` with in-memory rate-limited PIN sessions and safe validation logging.
- **Outbox Workers:**
  - `backend/worker/crm_sync.py` — Per-contact row-locked CRM projection worker with readback verification and backoff retries (up to 5 attempts).
  - `backend/worker/followups.py` — Leased outbox worker (`REMIND` / `CONFIRM`) with consent, workflow revision, and handoff suppression checks; marks ambiguous/expired dispatches `UNKNOWN` and escalates failures to advisor queue.
- **Backend Tests:**
  - `backend/test_foundation.py`, `backend/test_postgres.py`, `backend/test_followups.py`, `backend/test_demo_auth.py`, `backend/test_demo_auth_postgres.py`, `backend/test_voice_journey_postgres.py`, `backend/test_prepare_validation.py`, `backend/test_crm_sync.py`.

### Kipps Integration (`feat/kipps` — latest `e6aac26`)
- `integrations/kipps/client.py` — `KippsClient` & `KippsError` for Contacts CRUD (`create_contact`, `get_contact`, `update_contact`) and Tags (`list_tags`, `create_tag`, `get_tag`), with 10s timeout, read retries, and single-attempt writes.
- `integrations/kipps/projection.py` — `ContactsProjection` & `create_adapter()` connecting `backend.worker.crm_sync` to existing Kipps Contacts custom fields (`case_id`, `stage`, `summary`, `generation`) while preserving unrelated fields.
- `integrations/kipps/diagnostic.py` — Isolated webhook probe receiver for testing Kipps caller/sender metadata.
- `integrations/kipps/voice_auth_request.json`, `integrations/kipps/voice_function_mapping.json` — Kipps Voice Agent function schemas and mappings.
- `integrations/kipps/KIPPS_INTEGRATION.md`, `integrations/kipps/CAPABILITY_MATRIX.md`, `integrations/kipps/SENDER_PROBE.md` — Capability matrix, manual Voice Agent prompt, and probe docs.
- Tests & Smoke: `integrations/kipps/test_client.py`, `integrations/kipps/test_diagnostic.py`, `integrations/kipps/test_projection.py`, `integrations/kipps/smoke.py`.

### Advisor UI & Demo Docs (`feat/advisor-demo` — latest `cce7dee`)
- `advisor_ui/index.html`, `advisor_ui/advisor.css`, `advisor_ui/app.mjs`, `advisor_ui/service.mjs` — Minimal service advisor workspace supporting both fixture mode and live staff API mode (`?mode=api`) for viewing pending escalations, completing service, and acknowledging cases.
- `advisor_ui/service.test.mjs` — Node tests covering fixture behavior, staff request paths/headers, and payloads.
- `demo/SPRINT_1_JOURNEYS.md`, `demo/synthetic-records.json`, `docs/JUDGING_CHECKLIST.md`, `advisor_ui/WIREFRAME.md`, `advisor_ui/README.md`.

### QA & Acceptance Harness (`test/quality` — latest `726a503`)
- `tests/booking_checks.py`, `tests/test_booking_checks.py`, `tests/test_backend_flow.py`, `tests/test_voice_session_scope.py`, `tests/test_crm_readback_retry.py`.
- `tests/TEST_REPORT.md`, `tests/SECURITY.md` — Acceptance matrix (`OWN`, `BOOK`, `REPLAY`, `RACE`, `STATE`, `MOVE`, `SAFE`, `PAUSE`, `PERSIST`, `CRM`, `UNKNOWN`, `EVENT`, `INPUT`, `CLOSE`, and `VOICE-*` cases) and execution logs.

---

## 3. Incomplete / Half-Written Code & Bugs

### Uncommitted / Git Workspace Issues
- **All implementation branches are unmerged:** `main` has none of the code from `feat/backend`, `feat/kipps`, `feat/advisor-demo`, `test/quality`, `arch/demo-pin`, or `arch/voice-channel`.
- **Untracked file in `main`:** `FORGE-3a33215-Walkthrough.md` (runbook for an older backend commit `3a33215`).
- **Stale/prunable worktrees:** `.git/worktrees/` lists 7 worktrees (`autocare-atlas`, `autocare-forge`, `autocare-nexus`, `autocare-pixel`, `autocare-sentinel`, etc.) whose directories are no longer present on disk, which can block checking out those branches in `autocare-ai` until pruned (`git worktree prune`).
- **No `TODO`/`FIXME`/`NotImplementedError` markers** were found in source files across branches, but several **features and integration seams are explicitly unbuilt or unverified** per `tests/TEST_REPORT.md`, `integrations/kipps/KIPPS_INTEGRATION.md`, and `docs/JUDGING_CHECKLIST.md`:

### Incomplete Features & Integration Gaps
1. **Outbound Follow-up Delivery (`REMIND` & `CONFIRM`) is not wired to Kipps:**
   - `feat/backend:backend/worker/followups.py` implements `run_once(engine, worker, lookup, send)` as a library function using a simulated dispatcher in tests.
   - There is **no CLI/worker runner** for `followups.py` (unlike `crm_sync.py`), **no Kipps workflow/template adapter** implemented in `integrations/kipps/` to trigger `REMIND`/`CONFIRM` templates or look up fresh consent/destination, and **no delivery-receipt reconciliation** endpoint/poller for `UNKNOWN` -> `DELIVERED`.
2. **Voice Confirmation Correlation & Live Kipps Voice Flow:**
   - `backend/api/demo_voice.py` supports `prepare` and `execute`, but `verify_confirmation` in `create_app` is optional/unwired by default (`verify_confirmation=None`), and `tests/TEST_REPORT.md` notes that attributable booking confirmation and live fresh-call PIN isolation remain unverified on Kipps Voice Agent.
3. **Native Human Handoff & Transfer:**
   - `handoff.native_status` remains `UNVERIFIED`; Kipps native human assignment/transfer suppression and resumption have no live tenant evidence yet.
4. **Live CRM Readback on Existing Persisted Complaint:**
   - `tests/TEST_REPORT.md` notes that complaint `0f69e622-c36c-437e-a6a6-9d27422f9bf9` (`RECEIVED`) had `CRM_SYNC` `READY` in PostgreSQL, and combined worker+adapter retry tests passed with a *simulated* Contacts client (`test_crm_readback_retry.py`), but live end-to-end CRM readback against the Kipps tenant for that flow is still pending.
5. **Demo & Submission Deliverables (`docs/JUDGING_CHECKLIST.md`):**
   - All 5 judging checklist items are unchecked (`[ ]`), including recording the working Kipps agent journey and 5-minute demo video.

---

## 4. Recommended Next Steps

1. **Clean up Git worktrees and merge/integrate branches onto `main` (in dependency order):**
   - Run `git worktree prune` to clear the 7 missing worktree registrations.
   - Review and merge `arch/voice-channel` and `arch/demo-pin` first (contracts), followed by `feat/backend`, `feat/kipps`, `feat/advisor-demo`, and `test/quality` (respecting `AGENTS.md` PR/merge rules).
   - Remove or archive the untracked `FORGE-3a33215-Walkthrough.md` once `feat/backend`'s `backend/README.md` is merged.
2. **Verify the integrated test suites locally:**
   - Backend + PostgreSQL tests (`backend/` + `tests/test_voice_session_scope.py` + `tests/test_crm_readback_retry.py`) against a disposable `postgres:16-alpine` container.
   - Kipps unit/projection tests (`python -B -m unittest discover -s integrations/kipps -v`).
   - Advisor UI tests (`node --test advisor_ui/service.test.mjs`).
3. **Complete the remaining Kipps outbound & voice wiring:**
   - Add a Kipps follow-up adapter in `integrations/kipps/` (for `REMIND` / `CONFIRM` template workflow triggers and consent lookup) and a runnable CLI loop/entry point for `backend/worker/followups.py`.
   - Wire `verify_confirmation` (or keep booking confirmation advisor-assisted as noted in `tests/TEST_REPORT.md` if Kipps voice correlation is unavailable) and capture live Kipps tenant evidence for `CRM_SYNC`, `REMIND`, `CONFIRM`, and handoff.
4. **Execute Sprint 1 Acceptance & Demo Recording:**
   - Run the remaining pending cases in `tests/TEST_REPORT.md` against the integrated codebase and complete `docs/JUDGING_CHECKLIST.md` for submission.
