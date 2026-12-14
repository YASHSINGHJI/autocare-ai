# Kipps integration boundary

These are AutoCare adapter responsibilities. Provider URLs, field IDs and credential syntax are tenant configuration verified by NEXUS. Capability evidence belongs in integrations/kipps/ and can evolve without changing shared contracts.

| Operation | Required behavior | Evidence from the recorded synthetic tenant check |
|---|---|---|
| Agent action | Authenticate caller, bind verified contact, preserve operation identity across retries | API function documented; trusted identity, auth and replay mechanism need tenant test |
| Contact binding | Resolve one contact by verified channel identity, reconcile lookup before repeating an ambiguous create | Create, update by ID and read-back verified. Trusted sender-to-contact mapping remains unverified |
| CRM projection | Write case ID, stage, concise summary and generation to configured custom fields only | Two text fields and RECEIVED to CLASSIFIED stage/summary read-back verified. Generation, preservation of unrelated fields and worker replay still need tests |
| Messaging | Read current preferences and E.164 destination; send approved locale-specific template via configured workflow | Workflow/template node documented; opt-in mapping, trigger auth and delivery correlation need tenant test |
| Human handoff | Give advisor case ID, reason, language, summary and appointment context; preserve case suppression until acknowledged and released | Native agent handoff documented; routing, context transfer and handback need tenant test |

Sources: [WhatsApp agent API functions](https://docs.kipps.ai/whatsapp-agents/whatsapp-ai-agent/function-call/api-function), [built-in functions](https://docs.kipps.ai/whatsapp-agents/whatsapp-ai-agent/function-call/built-in-functions), [Contacts API specification](https://backend.kipps.ai/api/schema/), [template node](https://docs.kipps.ai/workflow-campaign/nodes/whatsapp-template-node).

## Sprint 1 evidence and release conditions

[Recorded tenant evidence](integrations/kipps/KIPPS_INTEGRATION.md) verifies outbound Contacts authentication as `Authorization: Api-Key <key>`. Use a separate inbound AutoCare credential. This identifies the integration caller only. Before enabling customer discovery or mutation, obtain a redacted synthetic call proving sender provenance and that model-controlled fields cannot replace it. Require unique trusted mapping to a provisioned contact. Unknown or ambiguous mappings fail closed.

The fixed adapter does not depend on dynamic paths, query strings, dynamic headers, invocation IDs or retry metadata. Their support is undetermined. Stable action tokens handle execution replay. Evidence for authenticated reply correlation is a separate gate for customer-confirmed actions. Record observed fields and provenance in the capability matrix before transport approval.

Treat every workflow trigger as potentially executing again and creating or updating a contact. Send only verified required fields for the bound destination. Check consent and any effect on existing contact fields using a synthetic record before enabling dispatch. Never retry an ambiguous workflow submission without reconciliation. Trigger acceptance does not establish either WhatsApp delivery.

Escalation commits the handoff row, case events and invalidation of customer jobs together. The pending handoff row itself is the durable notification in the authenticated advisor queue (GET /v1/handoffs?status=PENDING, staff only). Return case ID, reason, language, summary and appointment context. Keep pending entries visible until a staff acknowledgement; repeated pickup uses the same handoff. Native assignment is conversation-level. The agent may request its documented handoff function; backend initiation, transfer and handback remain unverified. An advisor checks the native conversation and records observed assignment or handback with actor, timestamp and available reference. On failure or ambiguity leave the case escalated and allow manual assignment. Local acknowledgement alone cannot mark native handback or resume automation.

## CRM reconciliation

Publish after the case transaction commits. Choose the sole open case, otherwise the most recently updated terminal case then ID. Serialize publication per contact. Always read the latest desired generation. Coalesce stale jobs, patch only AutoCare projection fields, then read back the expected fields and generation. A timeout, mismatch or remote edit triggers read-back and repair from current PostgreSQL state. Leave projected_generation behind until confirmed. Use bounded exponential retries with jitter and a visible failed queue for advisor repair. Periodically compare projection fields to catch late remote writes. Never write consent or contact preferences during repair.

## Follow-up dispatch and reconciliation

Initial timing assumption: reminder 24 hours before booking, immediately for a nearer future slot; confirmation immediately after service completion. Suppress a past reminder. Claim due jobs with a short database lease using SKIP LOCKED, then commit. Read current consent, preferred language and destination from Contacts for each attempt. Missing or unavailable consent blocks dispatch. A definite opt-out cancels the job.

Immediately before dispatch, lock and recheck the lease token, workflow revision, case, active handoff and appointment identity/status. Require BOOKED/BOOKED and a future slot for REMIND; require AWAITING_CONFIRMATION/COMPLETED for CONFIRM. Suppress obsolete jobs. Mark DISPATCHING durably before the external call. Serialize the final check and dispatch against case changes using a bounded per-case advisory lock shared with commands, outside any open write transaction. A revocation or remote delivery after dispatch cannot recall a submitted message.

Job progression: READY or RETRY → CLAIMED → DISPATCHING → ACCEPTED → DELIVERED. Definite pre-send transient failures may retry; permanent failures become FAILED. Expired CLAIMED leases are reclaimable. Lost responses, expired DISPATCHING or unverifiable acceptance become UNKNOWN. Never resend UNKNOWN on a timer. Match provider evidence to attempt/reference, record DELIVERED only with delivery proof; reconcile in provider history manually if no verified lookup exists. Retry only after authoritative proof of non-submission or definitive retry-safe failure. Keep unknown and delivered attempts associated with their appointment when revisions change. Escalate unresolved failures to an advisor. Handoff failure leaves the complaint ESCALATED and available for manual pickup.
