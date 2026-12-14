# Complaint lifecycle

Every edge below is a closed allowlist. A domain command locks the complaint, checks caller, version, event and guards, then writes the new state, history, appointment changes and jobs together. The AI cannot set a state. Dates, message delivery and customer silence cannot close a complaint.

```mermaid
stateDiagram-v2
  [*] --> Active
  state Active {
    [*] --> RECEIVED
    RECEIVED --> CLASSIFIED: classify
    CLASSIFIED --> BOOKED: book
    BOOKED --> BOOKED: reschedule
    BOOKED --> IN_SERVICE: check in
    IN_SERVICE --> AWAITING_CONFIRMATION: complete service
    AWAITING_CONFIRMATION --> REOPENED: issue persists
    REOPENED --> CLASSIFIED: reassess
  }
  AWAITING_CONFIRMATION --> CLOSED: customer confirms
  Active --> ESCALATED: handoff required
  ESCALATED --> Active: advisor resumes saved substate
  Active --> CANCELLED: eligible withdrawal
  ESCALATED --> CANCELLED: eligible advisor withdrawal
  CLOSED --> [*]
  CANCELLED --> [*]
```

| Event | Source | Destination and guards |
|---|---|---|
| Save | New | RECEIVED after binding verified contact and owned vehicle |
| Classify | RECEIVED, REOPENED | CLASSIFIED for supported category, sufficient evidence and no safety or handoff flag. Any safety flag, explicit human request or inconclusive assessment takes priority and escalates |
| Book | CLASSIFIED | BOOKED with a free future slot |
| Reschedule | BOOKED | BOOKED with replacement booking committed atomically |
| Check in | BOOKED | IN_SERVICE by advisor for the current booked appointment |
| Complete service | IN_SERVICE | AWAITING_CONFIRMATION by advisor with completion summary and completed appointment |
| Confirm | AWAITING_CONFIRMATION | CLOSED only on explicit positive customer response about this appointment |
| Issue persists | AWAITING_CONFIRMATION | REOPENED, linked to the completed appointment. Reassess, book another visit or escalate |
| Escalate | Any active substate | ESCALATED with saved prior state, reason, appointment and language. Pause automation immediately, request native handoff and surface pending cases for advisor acknowledgement |
| Acknowledge | ESCALATED | ESCALATED, advisor takes ownership. No automatic resumption |
| Resume | ESCALATED | Assigned advisor records disposition, clears safety concerns and confirms native handback. Restore saved state only if its booking guard still holds. Expired unstarted booking is cancelled and resumes at REOPENED. An in-service or completed appointment must match its saved state |
| Withdraw | RECEIVED, CLASSIFIED, BOOKED, REOPENED | CANCELLED on explicit customer withdrawal or advisor-recorded request. Release booked slot |
| Withdraw during handoff | ESCALATED | CANCELLED by assigned advisor only for a saved withdrawal-eligible state. Record reason and release any booking |

CLOSED and CANCELLED are terminal. A later report starts a new linked complaint. An unresolved response before closure reopens the same one. During service or confirmation an attempted withdrawal requires advisor handling. Acknowledgement and CRM updates never imply closure.

Increment case version for every accepted mutation. Increment workflow revision on booking, reschedule, check-in, completion, reopening, escalation, resumption, closure and cancellation. In the same transaction cancel obsolete pending/retry/claimed jobs before dispatch, retain attempt history, and enqueue only steps eligible in the new revision. A resumed booked case can schedule its reminder only if still timely and never previously sent or uncertain for that appointment; apply the equivalent rule to confirmation. Changing a booking creates a distinct appointment.
