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
| ID | Use a designated test conversation to invoke an authorized receiver. Compare configured platform metadata and model arguments across a retry. | Proven sender binding and stable operation identity, or documented absence. Mask customer identifiers and omit auth values. |
| DELIVERY | On a consenting test destination, book, receive reminder, complete service and receive confirmation. | Two distinct delivered messages matched to appointments, kinds and provider observations. Submission alone is insufficient. |
| PROJECTION | Follow the same case through the CRM stage changes. | Read-back matches expected case, stage and generation; unrelated fields and preferences preserved. |
| HANDOFF | Trigger safety escalation and advisor acknowledgement in a test conversation. | Redacted customer and advisor views show assignment, language, context and automation suppression until authorized handback. |

## Execution record

The initial run exercises the QA harness only. The worktree has a backend scaffold. Database, worker and live end-to-end outcomes remain unverified. The current state machine allows reassessment after reopening. Use the approved revision before pinning automatic escalation, one-active-complaint constraints, or the agent transport in executable product tests.
2026-12-14: Python 3.13.5 ran four harness self-tests, all passed. Product cases executed: zero.
