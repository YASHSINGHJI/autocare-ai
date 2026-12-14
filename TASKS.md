# Implementation sequence

| Step and owner | Depends on | Deliverable and acceptance |
|---|---|---|
| 0. ATLAS scaffold | Approved design | Review tree, deterministic transitions, constraints and adapter boundaries. Abhinav merges bootstrap |
| 1. NEXUS capability probe | Authorized tenant; independent of merge | Matrix with separate documented, experimentally verified and unverified columns, source, test date and redacted evidence for auth, identity, contact create/update, projection, both templates and native handoff. Unknown transport guarantees stay explicit |
| 2. FORGE persistence | 0 merged | Migration on disposable PostgreSQL; load synthetic contact bindings, vehicles and non-overlapping slots. Prove FK ownership, active occupancy, rollback, revisioned uniqueness and clean database setup |
| 3. FORGE commands | 2 | Implement exact HTTP and event guards. Race booking and rescheduling, replay commands and reject stale updates. Failed moves preserve original booking |
| 4. NEXUS adapter | 0 merged, 1 evidence | Round-trip custom fields, preserve CRM preferences, bind agent principal, resolve consent and correlate template outcomes. Show English and Hindi journeys plus acknowledged native handoff |
| 5. FORGE worker | 2, adapter boundary; integration requires 3 and 4 | Restart between claim and dispatch, after dispatch and before acknowledgement. No replay of unknown sends. Reschedule, reopen, opt out and escalate while jobs are queued. Repair a failed CRM projection from current state |
| 6. SENTINEL acceptance | 0 for contract fixtures; 3–5 for integrated run | PostgreSQL concurrency tests, ownership/role isolation, deterministic illegal-edge rejection, handoff suppression/resume, stale job cancellation and reconciliation under timeouts. Verify delivered evidence for both steps |
| 7. PIXEL walkthrough | 0 for script; 6 for evidence | Record WhatsApp intake, classification, booking, reminder, advisor completion, confirmation and closure. Demonstrate unresolved response, safe escalation and a second language. Optional advisor UI limited to completion and acknowledgement |
| 8. Abhinav review | 6–7 | Inspect redacted evidence against organizer criteria, decide submission eligibility, approve release and merge |

## Decisions to validate in implementation

The first demo assumes one service timezone, one unit of capacity per fixed slot, preverified vehicle fixtures and English/Hindi templates. Confirm lead time and the contact-level current-case display with Abhinav before demo freeze. Tenant evidence gates external sends and authenticated agent writes. Staff credentials are separate from customer actions. A receipt from the workflow trigger alone cannot pass delivery acceptance.
