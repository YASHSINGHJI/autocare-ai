# Kipps integration boundary

These are AutoCare adapter responsibilities. Provider URLs, field IDs and credential syntax are tenant configuration verified by NEXUS. Capability evidence belongs in integrations/kipps/ and can evolve without changing shared contracts.

| Operation | Required behavior | Evidence at bootstrap |
|---|---|---|
| Agent action | Authenticate caller, bind verified contact, preserve operation identity across retries | API function documented; trusted identity, auth and replay mechanism need tenant test |
| Contact binding | Resolve one contact by verified channel identity, reconcile lookup before repeating an ambiguous create | Contact lookup/create/update documented in provider schema per NEXUS; tenant test pending |
| CRM projection | Write case ID, stage, concise summary and generation to configured custom fields only | Custom fields documented; mappings, read-back and update behavior need tenant test |
| Messaging | Read current preferences and E.164 destination; send approved locale-specific template via configured workflow | Workflow/template node documented; opt-in mapping, trigger auth and delivery correlation need tenant test |
| Human handoff | Give advisor case ID, reason, language, summary and appointment context; preserve case suppression until acknowledged and released | Native agent handoff documented; routing, context transfer and handback need tenant test |

Sources: [WhatsApp agent API functions](https://docs.kipps.ai/whatsapp-agents/whatsapp-ai-agent/function-call/api), [built-in functions](https://docs.kipps.ai/whatsapp-agents/whatsapp-ai-agent/function-call/built-in-functions), [Contacts API specification](https://backend.kipps.ai/api/schema/), [template node](https://docs.kipps.ai/workflow-campaign/nodes/whatsapp-template-node).

## CRM reconciliation

Publish after the case transaction commits. Choose the newest open case by created_at then ID, otherwise the most recently updated terminal case then ID. Serialize publication per contact. Always read the latest desired generation. Coalesce stale jobs, patch only AutoCare projection fields, then read back the expected fields and generation. A timeout, mismatch or remote edit triggers read-back and repair from current PostgreSQL state. Leave projected_generation behind until confirmed. Use bounded exponential retries with jitter and a visible failed queue for advisor repair. Periodically compare projection fields to catch late remote writes. Never write consent or contact preferences during repair.

## Follow-up dispatch and reconciliation

Initial timing assumption: reminder 24 hours before booking, immediately for a nearer future slot; confirmation immediately after service completion. Suppress a past reminder. Claim due jobs with a short database lease using SKIP LOCKED, then commit. Read current consent, preferred language and destination from Contacts for each attempt. Missing or unavailable consent blocks dispatch. A definite opt-out cancels the job.

Immediately before dispatch, lock and recheck the lease token, workflow revision, case, active handoff and appointment identity/status. Require BOOKED/BOOKED and a future slot for REMIND; require AWAITING_CONFIRMATION/COMPLETED for CONFIRM. Suppress obsolete jobs. Mark DISPATCHING durably before the external call. Serialize the final check and dispatch against case changes using a bounded per-case advisory lock shared with commands, outside any open write transaction. A revocation or remote delivery after dispatch cannot recall a submitted message.

Job progression: READY or RETRY → CLAIMED → DISPATCHING → ACCEPTED → DELIVERED. Definite pre-send transient failures may retry; permanent failures become FAILED. Expired CLAIMED leases are reclaimable. Lost responses, expired DISPATCHING or unverifiable acceptance become UNKNOWN. Never resend UNKNOWN on a timer. Match provider evidence to attempt/reference, record DELIVERED only with delivery proof; reconcile in provider history manually if no verified lookup exists. Retry only after authoritative proof of non-submission or definitive retry-safe failure. Keep unknown and delivered attempts associated with their appointment when revisions change. Escalate unresolved failures to an advisor. Handoff failure leaves the complaint ESCALATED and available for manual pickup.
