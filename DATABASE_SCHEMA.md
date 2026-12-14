# PostgreSQL model

Design contract for FORGE's first migration. Use UUID primary keys unless specified, timestamptz in UTC, required fields by default, explicit enum/check constraints and restricted deletes for business records. Store domain tables in an unexposed schema accessible only to backend and worker roles. Restrict migration privileges to the migration role.

```mermaid
erDiagram
  CONTACT_LINK ||--o{ VEHICLE : owns
  CONTACT_LINK ||--o{ COMPLAINT : reports
  VEHICLE ||--o{ COMPLAINT : concerns
  COMPLAINT ||--|{ CASE_EVENT : records
  COMPLAINT ||--o{ APPOINTMENT : schedules
  SLOT ||--o{ APPOINTMENT : allocated
  COMPLAINT ||--o{ HANDOFF : requires
  COMPLAINT ||--o{ OUTBOX_JOB : emits
  APPOINTMENT o|--o{ OUTBOX_JOB : qualifies
  CONTACT_LINK ||--o{ ACTION_PROPOSAL : authorizes
  ACTION_PROPOSAL o|--o| COMMAND_RECEIPT : executes
  COMMAND_RECEIPT ||--o{ CASE_EVENT : produces
```

| Table | Columns and invariants |
|---|---|
| contact_link | id, kipps_contact_id unique, projection_generation bigint, projected_generation bigint default 0. Store only stable CRM identity and sync bookkeeping locally |
| vehicle | id, contact_id FK, display_label, unique(id, contact_id). Verified ownership provisioned by advisor before intake |
| complaint | id, contact_id FK, vehicle_id, prior_complaint_id nullable self FK, description, language, category nullable, safety_flag, state, summary, version bigint, workflow_revision bigint, created_at, updated_at. Composite FK (vehicle_id, contact_id) prevents ownership mismatch. Prior case must belong to same customer |
| action_proposal | id, unique opaque token digest, contact_id FK, action, canonical arguments, expected_version nullable for create, created_at, expires_at, consumed_receipt_id nullable unique FK, confirmation_ref nullable. Enforce unique use of a verified confirmation per contact. Serialize preparation per contact to reuse an equivalent pending proposal. Store only the token digest for validation; use a reproducible keyed token over the random proposal ID to reissue the same outstanding token |
| command_receipt | id, principal_scope, key, request_hash, response_status, response_body, created_at. Unique(principal_scope, key). Hash covers method, path and canonical payload. Retain through the supported replay window, at least the full demo lifecycle |
| case_event | id, complaint_id FK, receipt_id FK, version, from_state nullable for save, to_state, event, actor_ref, reason, at. Unique(complaint_id, version). Append only |
| slot | id, service_resource, starts_at, ends_at, check ends_at > starts_at. Preseed fixed non-overlapping slots per resource with exclusion on overlapping time ranges or equivalent fixed aligned duration plus unique(resource,start) |
| appointment | id, complaint_id FK, slot_id FK, status (BOOKED, IN_SERVICE, COMPLETED, SUPERSEDED, CANCELLED), replaces_id nullable self FK, completed_at nullable. Partial unique indexes on slot_id and separately complaint_id where status in (BOOKED, IN_SERVICE) |
| handoff | id, complaint_id FK, prior_state, reason, context_summary, status (PENDING, ACKNOWLEDGED, RELEASED), advisor_ref nullable, acknowledged_at nullable, disposition nullable. native_status (UNVERIFIED, ASSIGNED, HANDED_BACK), external_ref nullable, reconciled_at nullable. One unreleased handoff per case. Index pending handoffs by status and creation time (created_at required) for durable advisor pickup |
| outbox_job | id, complaint_id FK, appointment_id nullable FK, kind (REMIND, CONFIRM, CRM_SYNC), workflow_revision, projection_generation nullable, status, due_at, attempts, lease_token, lease_owner and lease_until nullable, provider_ref nullable, last_error_code nullable, updated_at. Require an appointment for customer messages and a projection generation for CRM_SYNC |

Enforce one open case with a partial unique index on complaint(contact_id) WHERE state NOT IN ('CLOSED','CANCELLED'), including ESCALATED and REOPENED. Competing create commands return 409 active_case_exists with the owned active case ID. A persists command writes two consecutive versioned events under one receipt in one transaction.

Partial unique (complaint_id, workflow_revision, kind) for REMIND/CONFIRM. Unique (complaint_id, projection_generation) for CRM_SYNC. Index due_at for ready/retry jobs, lease_until for claimed jobs and contact_id/state for case selection. Index referencing FKs used for joins. Select related appointments by complaint and ID together.

Serialize writes per contact then complaint; lock affected slots in ascending ID order. Rescheduling releases old occupancy and claims new occupancy inside one transaction. A conflict rolls back both changes. Save the command receipt, domain rows and outbox atomically. Concurrent identical keys replay the committed result. Lock the contact link and allocate its next projection generation on each projected change, including case creation and terminal transitions.
