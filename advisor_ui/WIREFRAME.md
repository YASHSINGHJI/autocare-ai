# Service advisor wireframe

Static concept using Kiran’s synthetic case from the [Hindi/Hinglish rehearsal](../demo/SPRINT_1_JOURNEYS.md). The first screen gives advisors the reason for handoff, the current appointment and one action for the selected case.

```text
Service desk

Escalated cases                DEMO-C02 · White compact SUV
--------------------------     ------------------------------
DEMO-C02  Pending pickup       Escalated · Pending pickup
Blower still cuts out          Blower still cuts out after service
Hindi / Hinglish               Issue unresolved after service

                               Appointment
                               Completed · Cabin blower inspection

                               Complaint history
                               1. Customer reported intermittent blower
                               2. Advisor completed service
                               3. Customer reported issue again
                               4. Case escalated · Follow-ups paused

                               [ Acknowledge case ]
```

- **Queue.** Show pending and acknowledged escalations with language and concise reason. Lead with the case that needs pickup.
- **Case details.** Show the service event history, current appointment status and the escalation reason. Keep time and actor on each history entry in an implementation.
- **Acknowledge case.** Enable for an authenticated advisor on a pending handoff. After success show the assigned advisor and keep the case escalated with follow-ups paused. Refresh status on a stale-version response before permitting another attempt.
- **Complete service.** Show only for the current `IN_SERVICE` appointment with a required service summary. On success show `AWAITING_CONFIRMATION`. The view above shows an already completed appointment, so only acknowledgement is actionable.
- **Layout.** Keep the queue and case pane left aligned. On narrow screens, stack them in reading order. Use text labels for status, visible focus and a concise success or error message beside the action.

See [advisor commands](../API_CONTRACTS.md) and [lifecycle guards](../STATE_MACHINE.md).
