# AutoCare HTTP v1

JSON over HTTPS. Authenticate the integration caller and bind customer commands to a trusted channel contact identity outside model-generated arguments. Advisor commands require a separately authenticated staff principal. Deny requests when either binding cannot be proved. The routes below are internal REST contracts. Every customer resource lookup is scoped by contact. Opaque UUIDs identify resources. Dates are RFC 3339 UTC.

| Method and path | Authorized caller | JSON input or query | Success |
|---|---|---|---|
| POST /v1/complaints | Customer via agent | vehicle_id, description, language, optional prior_complaint_id | 201 case |
| GET /v1/slots | Customer via agent | complaint_id, date (service-local YYYY-MM-DD) | 200 slots [{id,starts_at,ends_at}] |
| GET /v1/complaints/{id} | Bound customer or advisor | none | 200 case |
| POST /v1/complaints/{id}/classify | Agent | category (mechanical, electrical, service_quality, other), safety_flag, assessment (clear, uncertain) | 200 classified or escalated case |
| POST /v1/complaints/{id}/book | Customer via agent | slot_id | 200 case with appointment_id |
| POST /v1/complaints/{id}/reschedule | Customer via agent | appointment_id, slot_id | 200 case with replacement appointment_id |
| POST /v1/complaints/{id}/check-in | Advisor | appointment_id | 200 case |
| POST /v1/complaints/{id}/complete-service | Advisor | appointment_id, summary | 200 case |
| POST /v1/complaints/{id}/resolution | Customer via agent | appointment_id, outcome (resolved, persists) | 200 closed or escalated case |
| POST /v1/complaints/{id}/cancel | Customer via agent or advisor | reason | 200 case, subject to withdrawal guards |
| POST /v1/complaints/{id}/escalate | Agent or advisor | reason (safety, uncertainty, customer_request, operational), context_summary | 200 escalated case |
| GET /v1/handoffs | Advisor | status=PENDING | 200 pending handoffs with case, language, reason, summary and appointment context |
| POST /v1/complaints/{id}/reconcile-handoff | Assigned advisor | observed_status (ASSIGNED, HANDED_BACK), optional external_ref | 200 escalated case with recorded native observation |
| POST /v1/complaints/{id}/acknowledge | Advisor | none | 200 case |
| POST /v1/complaints/{id}/resume | Assigned advisor | disposition, safety_cleared, native_handback_confirmed | 200 case |

Case response includes id, state, version, workflow_revision, language and nullable appointment_id. Every internal command POST takes Idempotency-Key. Each existing-case POST also takes expected_version as a required integer JSON field. Replay matching receipts after authentication and ownership checks, before version checks. Never derive an idempotency key from message text alone. Same key with changed payload or stale version returns 409. A conflict permits a new attempt only after refreshing state and obtaining the intended action.

## Proposed Agent functions

All paths below are fixed AutoCare POST URLs with JSON bodies. No dynamic URL, query or credential header is required. The adapter verifies a dedicated integration credential and separately resolves the platform-bound sender before any lookup. Ignore caller-supplied customer identifiers for binding. Reject an unbound sender with 403 and expose no customer data.

| Path | Input | Result |
|---|---|---|
| /agent/v1/context | {} | Owned vehicles [{id, display_label}] and active_case (case or null) |
| /agent/v1/slots | complaint_id, date | Available slot IDs and times scoped to that case |
| /agent/v1/prepare | action, arguments, expected_version for an existing case | Opaque action_token, expires_at and a server-built summary of the exact action, vehicle and appointment/slot when applicable |
| /agent/v1/execute | action_token | The corresponding internal command result |

Prepare accepts only customer operations: create, classify, book, reschedule, resolution, cancel and escalate. Arguments match the corresponding REST command including complaint_id on existing cases. Scope and validate all resource IDs at prepare and execute. Prepare records the immutable payload, observed version and bound contact. It creates no case or booking and reserves no slot. Expire unused tokens after ten minutes. Use the token record ID as the operation key across execution retries. Identical prepares for the same principal, action, canonical arguments and version reuse the outstanding token. A stale case or occupied slot requires fresh context, proposal and confirmation.

For book, reschedule, cancel and resolution, show the exact summary in the customer's language and obtain an explicit reply to that proposal. Execute requires independently attributable inbound confirmation evidence bound to this contact, proposal and action after preparation. A token proves proposal integrity only. Bind confirmation through the trusted channel context accompanying execute, or a separately verified inbound event matched to this proposal. A model boolean, generated quote or a reused reply cannot satisfy this guard. If the integration cannot correlate a customer reply, leave the proposal unexecuted and refer to staff. A verified negative service outcome selects persists and triggers escalation. Silence leaves the case open. Safety escalation requires no customer confirmation.

After authentication and ownership checks, replay an already committed receipt before checking expiry or expected_version. First execution locks the proposal and rechecks the current version and all guards. Commit consumption, receipt, domain writes and jobs together. A repeated token returns the original response. A fresh token cannot bypass active-case, state or booking constraints. Discovery is read-only and requires no idempotency key.

Errors return {code, message, request_id}. Use 401 for invalid caller credentials, 403 for insufficient role, 404 for missing or foreign customer resources, 409 for slot_taken, stale_version, invalid_transition or key_reused, and 422 for malformed fields. No tokens, full phone numbers or conversation text in logs. Optional advisor UI calls the same API for service completion and escalation acknowledgement. Staff provisioning and vehicle verification are controlled demo fixtures for the MVP.

## Controlled voice demo authentication (ADR 0005)

Abhinav approved this exception for pre-provisioned synthetic customers only. It replaces the native caller-number prerequisite for this demo. Authenticate the integration with its dedicated bearer credential on every function request.

| Function | Request | Result |
|---|---|---|
| POST /agent/v1/authenticate | JSON strings customer_id and support_pin | 200 with opaque session_token and expires_at (UTC). Return Cache-Control: no-store. |
| Existing context, slots, prepare and execute functions in demo voice mode | Existing JSON fields plus session_token | Resolve the principal from server-side session state before any customer lookup. Strip the token before calling the existing service. |

Use a generic 401 for invalid credentials or expired sessions and 429 for throttled attempts. Verification may read only the provisioned authentication fixture before success. No pre-auth database or CRM writes. See ADR 0005 for limits and credential handling. All ownership, proposal confirmation, idempotency and lifecycle guards continue to apply.
