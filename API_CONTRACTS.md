# AutoCare HTTP v1

JSON over HTTPS. Authenticate the integration caller and bind customer commands to a trusted channel contact identity outside model-generated arguments. Advisor commands require a separately authenticated staff principal. Deny requests when either binding cannot be proved. Every customer resource lookup is scoped by contact. Opaque UUIDs identify resources. Dates are RFC 3339 UTC.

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
| POST /v1/complaints/{id}/resolution | Customer via agent | appointment_id, outcome (resolved, persists) | 200 closed or reopened case |
| POST /v1/complaints/{id}/cancel | Customer via agent or advisor | reason | 200 case, subject to withdrawal guards |
| POST /v1/complaints/{id}/escalate | Agent or advisor | reason (safety, uncertainty, customer_request, operational), context_summary | 200 escalated case |
| POST /v1/complaints/{id}/acknowledge | Advisor | none | 200 case |
| POST /v1/complaints/{id}/resume | Assigned advisor | disposition, safety_cleared, native_handback_confirmed | 200 case |

Case response includes id, state, version, workflow_revision, language and nullable appointment_id. Every POST takes Idempotency-Key. Each existing-case POST also takes expected_version as a required integer JSON field. Replay matching receipts after authentication and ownership checks, before version checks. Never derive an idempotency key from message text alone. Same key with changed payload or stale version returns 409. A conflict permits a new attempt only after refreshing state and obtaining the intended action.

Errors return {code, message, request_id}. Use 401 for invalid caller credentials, 403 for insufficient role, 404 for missing or foreign customer resources, 409 for slot_taken, stale_version, invalid_transition or key_reused, and 422 for malformed fields. No tokens, full phone numbers or conversation text in logs. Optional advisor UI calls the same API for service completion and escalation acknowledgement. Staff provisioning and vehicle verification are controlled demo fixtures for the MVP.
