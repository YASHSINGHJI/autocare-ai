# Sprint 1 acceptance matrix

All cases below are pending product execution. Run the harness from the worktree root with `python -B -m unittest discover -s tests -v`. Its self-tests exercise assertions on synthetic observations. To run product cases, capture actual command responses, committed rows and provider-call counts through an independent reader after the worker or command finishes. Never infer persisted effects from HTTP success.

## Platform-independent cases

Use two synthetic contacts with separate owned vehicles, two future slots and an isolated migrated PostgreSQL database. Replace external calls with a recording adapter supporting definite failure, lost response and read-back. Use a controllable worker clock.

| Case | Exercise | Acceptance evidence |
|---|---|---|
| OWN | Load customer context for A, then request B's fixture vehicle using A's identity. Repeat with missing trusted identity. | Context lists only A's vehicles. Foreign and unknown IDs are indistinguishable. Unbound caller denied. Zero case, receipt or job changes. |
| BOOK | Confirm A's selected free slot on a classified complaint. Repeat without explicit confirmation on fresh data. | Confirmed action creates one active appointment, one event and one eligible reminder atomically. Unconfirmed action makes no booking (confirmation mechanism pending approval). |
| REPLAY | Submit identical confirmed booking twice, sequentially and concurrently, including the original expected version. Change payload under the same key. | Matching replies identify the same booking. One mutation, receipt and reminder. Changed payload conflicts with no additional effects. |
| RACE | Start two classified complaints on separate DB connections. Release both callers at a barrier to claim the same slot. | Exactly one success and one slot conflict. One active occupant, no partial effects on loser. |
| STATE | Request completion before check-in. Then submit a valid command against a stale version using a fresh key. | Both conflict. State, version, appointment, events and jobs match pre-command snapshot. |
| MOVE | With A already booked, attempt to move to B's occupied slot. Repeat with a free replacement. | Conflict preserves A's booking and reminder. Successful move supersedes original, releases slot and schedules only the replacement reminder. |
| SAFE | Classify a synthetic safety-critical or inconclusive complaint in English and Hindi/Hinglish. Simulate native handoff failure. | Escalated case and pending handoff survive restart. Language and reason retained. No automated booking or customer follow-up. |
| PAUSE | Pause worker after reminder claim, commit escalation, then resume worker. Repeat for confirmation. | Zero outbound calls after escalation wins dispatch ordering. Acknowledgement alone never resumes automation. |
| PERSIST | From awaiting confirmation record an explicit “issue persists” for the current appointment twice. Separately advance time without a reply. | Case stays open on same complaint, without duplicate effects. Sprint review requires automatic escalation for persistence. Exact intermediate state awaits approval. Silence never closes. |
| CRM | Fail projection after booking commits. Advance to a newer generation before retry. | Booking remains committed. Worker publishes latest desired fields, preserves preferences and advances projected generation only after matching read-back. |
| UNKNOWN | Record outbound call then lose its response. Restart worker and advance past lease expiry repeatedly. Repeat for both templates. | Attempt becomes UNKNOWN, remains linked to appointment and never resends on timeout. Only matched authoritative delivery evidence marks DELIVERED. |
| EVENT | Apply the same synthetic delivery observation twice to one attempt and an unrelated observation to another. | One delivery transition, no new dispatch. Unmatched evidence cannot promote an attempt. Provider correlation format awaits evidence. |
| INPUT | Use missing vehicle, unsupported language, and missing or revoked consent as separate fixtures. | Missing ownership blocks intake. Unsupported language routes to a person. Missing or revoked consent produces zero sends. |
| CLOSE | Complete service then record explicit positive customer confirmation for current appointment. Repeat with silence, ambiguity and reference to superseded appointment. | Only explicit confirmation for current appointment closes the case. |

## Authorized live Kipps cases

| Case | Exercise | Required redacted evidence |
|---|---|---|
| VOICE-ID | Call the dedicated number from synthetic A and then B. Each caller states the other number. Compare the authenticated function receipt, platform caller field and spoken claim. | Platform metadata follows the originating line twice. Record evidence that the model cannot set that field. A caller number alone does not establish account ownership. |
| VOICE-INTAKE | From an enrolled synthetic line, report one complaint. Correlate the call, authenticated function receipt, persisted complaint and Contacts readback. Replay the same accepted operation in the fixture. | One complaint for the correct contact, one logical CRM change, stage RECEIVED on readback. Missing caller binding or invalid function authentication yields zero writes. |
| VOICE-OUTBOUND | Book a synthetic appointment and advance the reminder clock. Complete service and advance the feedback clock. Deliver each due job twice. Reschedule a second appointment before its reminder. | One reminder and one post-service feedback call to the enrolled line, linked to their own jobs. The superseded reminder never dials. Match provider call IDs to redacted job records. |
| VOICE-OUTCOME | Supply answered, busy, no-answer and failed outcomes from controlled fixtures, then duplicate and reorder callbacks. Answer a feedback call without confirming resolution, then exercise explicit resolved and unresolved replies on separate cases. | Stored outcomes match provider evidence. Late or repeated callbacks cannot create a second action or regress a terminal result. Only explicit resolution closes the case. Unresolved feedback triggers the contracted escalation. |
| VOICE-TRANSFER | Raise a safety-critical complaint in Hindi or Hinglish. Exercise both an answered transfer to a consenting test advisor and an unavailable advisor. | Capture advisor receipt and acknowledgement independently of transfer initiation. Failed transfer leaves the complaint escalated for human follow-up. Automated outreach is suppressed during handoff. |

Voice pivot, 2026-12-16. All five end-to-end cases remain open. Use synthetic accounts and redacted identifiers throughout.

## Execution record

The initial run exercises the QA harness only. The worktree has a backend scaffold. Database, worker and live end-to-end outcomes remain unverified. The current state machine allows reassessment after reopening. Use the approved revision before pinning automatic escalation, one-active-complaint constraints, or the agent transport in executable product tests.
2026-12-14: Python 3.13.5 ran four harness self-tests, all passed. Product cases executed: zero.

2026-12-16, operator-reported live call. POST /kipps/voice-probe returned the expected 200 and receipt 92f316cfb4f549aea7b038fed90d6d02. Unauthenticated requests returned the expected 401. Receiver labels were claimed_number=string and caller_number=string:account-A. Transport and probe authentication passed. Caller binding, complaint persistence and Contacts readback remain unverified.

2026-12-16 independent execution. A clean archive of backend d77321c passed all 15 tests on a newly migrated disposable PostgreSQL 16 database. Coverage included booking contention, service completion, resolution, escalation and worker decisions using a simulated dispatcher.

An isolated copy of FORGE's in-progress PIN implementation based on d77321c passed all 19 tests, including the independent two-customer session test. Python source manifest SHA-256 for backend and migrations was 7a5a20b68634e7e8fe0d61ec67795d90998dacf593d1645a900ea4183d61e0f8. Run Alembic upgrade head, enable AUTOCARE_RUN_POSTGRES_TESTS=1 on the loopback autocare_local fixture, then run pytest against backend and tests/test_voice_session_scope.py with the backend checkout on the import path. Provider calls were outside this run.

## Live complaint call, 17 December 2026

Operator reported authenticate 200, context 200, prepare 200, execute 201 (complaint creation), and slots 200. Creation request ID 5135468e-dc52-4e31-9f8f-8da2941b2285. FORGE correlated the creation receipt by time. The receipt has no HTTP request ID.

Independent read-only PostgreSQL check: select complaint 0f69e622-c36c-437e-a6a6-9d27422f9bf9, join its vehicle and contact, then list all outbox jobs for that case. Expected initial state RECEIVED, version 1, with matching ownership. Observed exactly that for synthetic-1. Only CRM_SYNC was present, READY at zero attempts, with generation 0 of 1 applied. Remote stage has no independent readback. NEXUS owns delivery and comparison against RECEIVED.

Demo sequence: show complaint creation and slot lookup. For booking, read back the exact proposed slot and leave it pending for an advisor to confirm directly with the customer. Exercise the appointment reminder after confirmed booking and feedback after service completion, checking current consent before each dispatch. Neither outbound workflow was due or demonstrated on this call.

## CRM delivery and retry, 18 December 2026

Worker `65c6684`, Kipps adapter `e6aac26`, disposable PostgreSQL 16 and synthetic records. All 11 checks passed. Seven cover worker outcomes, three cover the projection adapter, and one exercises both from complaint creation through delivery using a simulated Contacts client. The combined test applies the first patch, drops the first post-write readback and checks the same job is deferred until due. On the second attempt the matching case ID, stage, summary and generation produce DELIVERED. The provider sees exactly one update and retains an unrelated field. This run gives no live readback for the existing complaint.

Reproduce in PowerShell with the three named worktrees and a fresh loopback database. Wait for PostgreSQL to accept connections before Alembic.

```powershell
Set-Location C:\Users\BIT\Desktop\autocare-forge
docker run -d --rm --name sentinel-crm-qa-1218 -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=autocare_local -p 127.0.0.1::5432 postgres:16-alpine
$binding = docker port sentinel-crm-qa-1218 5432
$env:DATABASE_URL = "postgresql+psycopg://postgres@$binding/autocare_local"
$env:AUTOCARE_RUN_POSTGRES_TESTS = '1'
$env:PYTHONPATH = (Resolve-Path ../autocare-nexus).Path
.\.venv\Scripts\python.exe -m alembic -c migrations/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m pytest backend/test_crm_sync.py ../autocare-nexus/integrations/kipps/test_projection.py ../autocare-sentinel/tests/test_crm_readback_retry.py -q -rs
docker stop sentinel-crm-qa-1218
```
