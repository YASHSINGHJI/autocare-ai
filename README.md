# AutoCare AI

AutoCare AI is a voice-first automotive after-sales prototype. The workflow records complaints, books service, dispatches automated follow-up calls and gives the advisor unresolved cases with their appointment history.

## Demo preparation

- [English resolution and Hindi/Hinglish escalation journeys](demo/SPRINT_1_JOURNEYS.md)
- [Synthetic customers and vehicles](demo/synthetic-records.json)
- [Service advisor wireframe](advisor_ui/WIREFRAME.md)
- [Judging and submission checklist](docs/JUDGING_CHECKLIST.md)

## Architecture and integration evidence

FastAPI and PostgreSQL own complaint and appointment state. Kipps Voice Agent handles the customer conversation, and Kipps Contacts holds the CRM projection. Workers synchronize CRM state and dispatch automated follow-up calls.

- [Architecture](ARCHITECTURE.md) and [complaint lifecycle](STATE_MACHINE.md)
- [API contract](API_CONTRACTS.md), [database schema](DATABASE_SCHEMA.md) and [Kipps boundary](KIPPS_INTEGRATION_CONTRACT.md)
- [Kipps integration evidence](integrations/kipps/KIPPS_INTEGRATION.md)

## Sections to complete before submission

1. **Quick start and configuration.** Add tested local setup, migrations, demo fixture loading, health check and worker commands when merged.
2. **API examples.** Add representative requests and responses once the merged commands are runnable. Customer-scoped voice examples require verified session authentication or sender binding.
3. **Deployment and demo.** Add tested deployment steps, the recording and the evidence for both follow-up deliveries, CRM synchronization and escalation.
4. **Scope and limitations.** Identify live integration coverage and label any simulated or unverified steps.
