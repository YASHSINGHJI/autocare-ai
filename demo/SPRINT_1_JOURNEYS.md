# Sprint 1 demo rehearsal

Use [synthetic records](synthetic-records.json). These are demo aliases, not database IDs or an import format. Provision owned vehicles and bind each persona to an authorized, consenting test contact outside the repository. Use a future slot and format it in India time. Replace `<slot>` in the sample dialogue with the actual slot displayed to the customer. The sample replies below are rehearsal copy. Capture actual agent replies and approved template content during the live run.

## English journey · complaint resolved

| Beat | WhatsApp or advisor action | Evidence to capture |
|---|---|---|
| SAVE | Avery: “The AC in my blue hatchback is blowing warm air.” Agent: “I’ve saved the issue with your blue hatchback.” | Show the case ID, `RECEIVED` → `CLASSIFIED`, and matching Kipps Contacts stage read-back for the same synthetic case when the integrated run supports it. |
| ACTION | Agent offers a real available slot. Avery: “Yes, book <slot>.” Agent confirms after the booking commits. | Show `BOOKED` and the appointment ID. The agent waits for an explicit slot choice before booking. |
| FOLLOW-UP 1 | “Reminder: your blue hatchback service is booked for <slot>.” | Show the reminder arriving on the test handset and correlate it with the appointment and provider evidence. |
| Service | Advisor checks the vehicle in, then records completed AC service. | Show `IN_SERVICE` → `AWAITING_CONFIRMATION` and a completed appointment. |
| FOLLOW-UP 2 | “Is the AC cooling properly after your service?” Avery: “Yes, it’s cooling properly now.” | Show the confirmation prompt arriving, then the customer's explicit reply and `CLOSED` for the same case. Show the final CRM stage only after a matching read-back. |

## Hindi/Hinglish journey · complaint persists

| Beat | WhatsApp or advisor action | Evidence to capture |
|---|---|---|
| SAVE | Kiran: “Meri white SUV ka cabin blower beech-beech mein band ho jata hai.” Agent: “Maine white SUV ka blower issue record kar liya hai.” | Show the bound vehicle and case ID, then `RECEIVED` → `CLASSIFIED`. |
| ACTION | The agent offers an available slot. Kiran: “Haan, <slot> book kar dijiye.” | Show `BOOKED` after explicit confirmation. |
| FOLLOW-UP 1 | “Yaad rahe, aapki white SUV ki service <slot> par hai.” | Capture the authorized test handset receipt, or label this beat as rehearsal. |
| Service and FOLLOW-UP 2 | Advisor completes service. Agent asks: “Service ke baad blower theek chal raha hai?” Kiran: “Nahi, blower abhi bhi band ho raha hai.” | Show `AWAITING_CONFIRMATION`, the reply tied to the completed appointment, and the same case ID in `REOPENED`. |
| Human escalation | For the current bootstrap contract, Kiran adds “Mujhe service advisor se baat karni hai.” Use the persistent complaint alone as the trigger after the proposed automatic escalation rule is approved and implemented. | Show `ESCALATED`, automation paused, completed appointment context and advisor acknowledgement. Acknowledgement keeps the case `ESCALATED`. |

## Intended service and handoff sequence

```mermaid
sequenceDiagram
    participant Customer
    participant Agent as Kipps WhatsApp Agent
    participant App as AutoCare backend and worker
    participant Advisor
    Customer->>Agent: Report vehicle issue
    Agent->>App: Save and classify for bound contact
    Customer->>Agent: Confirm offered slot
    Agent->>App: Book slot
    App-->>Customer: Appointment reminder via Kipps workflow
    Advisor->>App: Check in and complete service
    App-->>Customer: Resolution prompt via Kipps workflow
    alt Explicitly resolved
        Customer->>Agent: Confirm repair worked
        Agent->>App: Close the case
    else Issue persists and customer requests an advisor
        Customer->>Agent: Report persistence and request an advisor
        Agent->>App: Reopen and escalate
        App-->>Advisor: Surface escalation and appointment context
        Advisor->>App: Acknowledge ownership
    end
```

The sequence shows the intended journey from [state machine](../STATE_MACHINE.md), [API contract](../API_CONTRACTS.md) and [Kipps boundary](../KIPPS_INTEGRATION_CONTRACT.md). The architecture review leaves trusted sender binding, agent transport and automatic escalation open. The paths above avoid assuming an agent-facing HTTP route or metadata format.

## Recording gates

- [ ] **SAVE and ACTION** Show bound identity, owned vehicle, persisted complaint and committed booking during one real run.
- [ ] **CRM** Reuse redacted evidence if needed, with a caption that it is isolated Contacts testing. The [Kipps integration notes](../integrations/kipps/KIPPS_INTEGRATION.md) record `RECEIVED` and `CLASSIFIED` write/read-back evidence. Integrated synchronization and later stage read-backs need their own capture.
- [ ] **Both WhatsApp deliveries** Capture the reminder and resolution prompt arriving on the authorized test handset. Only label a message delivered when receipt evidence exists. Acceptance and unknown delivery each remain separate statuses.
- [ ] **Handoff** Native Kipps/customer/advisor views are documented only. Use the advisor wireframe as a clearly labeled illustration until a redacted customer view and advisor assignment are captured.
- [ ] **Timing** If a rehearsal compresses the schedule, disclose the change. The bootstrap contract assumes a reminder 24 hours before booking or immediately for a nearer future slot, and a prompt immediately after service.