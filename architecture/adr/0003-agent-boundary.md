# ADR 0003. Customer commands and conversation ownership

Proposed for Abhinav's approval. Keep the fixed-URL adapter and advisor queue in FastAPI with the existing PostgreSQL transaction and worker. Provider capabilities are recorded separately from the inbound AutoCare contract.

Use a server-issued proposal to bind the customer, intended operation and expected case version. A fresh model-generated request ID cannot establish retry identity. Independent sender and confirmation evidence are required before enabling the corresponding agent operations. The cost is a prepare call and a short-lived database row per proposed action.

A contact has at most one nonterminal complaint because native assignment applies to a conversation. An unresolved repair creates two audit events in one transaction and immediately puts the same complaint in the advisor queue. This keeps ownership visible across failed or ambiguous native assignment.

## Acceptance before transport release

- An authenticated function with only a model-supplied phone receives no vehicle or case data. A bound synthetic contact sees only its own vehicles and active complaint.
- Concurrent intake produces one active case. Replaying a consumed booking token returns the same receipt after a version change. A stale proposal or failed replacement leaves the original booking intact.
- Booking, rescheduling, cancellation and resolution require a matching explicit customer response. Reusing a confirmation for another proposal fails.
- A persists response leaves two consecutive events, one open handoff and no eligible customer follow-up. A failed native assignment remains visible to an advisor across restart. Acknowledgement alone cannot resume messaging.
- Obtain redacted tenant evidence for the security bindings, CRM projection, workflow trigger behavior, both deliveries and native ownership transitions. Track each capability independently.
