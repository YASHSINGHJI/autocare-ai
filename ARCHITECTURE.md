# AutoCare AI

The customer reports a vehicle problem on WhatsApp, chooses a service slot, receives a reminder and confirms whether the repair worked. The case stays open until the customer confirms resolution, cancels, or an eligible withdrawal is confirmed. An escalated case stays open under advisor ownership.

```mermaid
flowchart LR
  Customer <--> Agent[Kipps WhatsApp Agent]
  Agent -->|fixed POST functions, subject to sender verification| API[FastAPI]
  Advisor -->|staff commands| API
  API --> Domain[Complaint and booking services]
  Domain -->|one transaction per command| PG[(PostgreSQL on Supabase)]
  PG <--> Worker[Outbox worker, same release]
  Worker --> Adapter[Kipps adapter]
  Adapter <--> CRM[Kipps Contacts]
  Adapter --> Workflow[Kipps template workflow]
  Workflow --> Customer
  Agent -->|native handoff| Advisor
```

One release has two entry points, HTTP and worker. Domain services depend on persistence and adapter interfaces. Only the integration package knows provider field IDs and wire formats. PostgreSQL owns vehicles, complaints, bookings, transitions and jobs. Contacts owns customer CRM data, destination and communication preferences. A CRM outage delays projection or messages without rolling back an accepted booking.

The agent submits structured observations and customer choices in the conversation language. Backend guards decide transitions. Use English and Hindi for the first demo, including approved follow-up templates and an advisor handoff carrying the original language. An unsupported language or unclear safety report goes to a person.

## Sprint 1 proposal for approval

Keep the agent adapter inside FastAPI. It maps fixed JSON calls to the existing domain services. Customer reads and writes require a platform-bound sender. One open complaint per contact aligns the case with conversation-level handoff. The local advisor queue remains available when Kipps assignment cannot be confirmed. [Decision and release checks](architecture/adr/0003-agent-boundary.md).

## Review map

- [Relational model](DATABASE_SCHEMA.md) and [lifecycle](STATE_MACHINE.md)
- [HTTP contract](API_CONTRACTS.md) and [Kipps boundary](KIPPS_INTEGRATION_CONTRACT.md)
- [Ownership and full tree](DIRECTORY_OWNERSHIP.md), [implementation plan](TASKS.md) and [architecture decisions](architecture/adr/)

Abhinav is the sole developer and merge authority. AI assistants have logical work areas. Abhinav owns organizer clarification about AI assistance. The demo prioritizes a clear automotive problem, workflow depth, WhatsApp-native actions, feasibility and escalation. [Organizer brief](https://www.kipps.ai/hackathon/new-age-india-2026)
