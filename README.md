# AutoCare AI

AutoCare AI is a WhatsApp-first automotive after-sales prototype. The planned workflow records complaints, books service, sends two follow-ups and gives the advisor unresolved cases with their appointment history.

## Demo preparation

- [English resolution and Hindi/Hinglish escalation journeys](demo/SPRINT_1_JOURNEYS.md)
- [Synthetic customers and vehicles](demo/synthetic-records.json)
- [Service advisor wireframe](advisor_ui/WIREFRAME.md)
- [Judging and submission checklist](docs/JUDGING_CHECKLIST.md)

## Architecture and integration evidence

FastAPI and PostgreSQL own complaint and appointment state. Kipps WhatsApp Agent handles the customer conversation, and Kipps Contacts holds the CRM projection. A worker dispatches automated follow-ups and reconciles delivery.

- [Architecture](ARCHITECTURE.md) and [complaint lifecycle](STATE_MACHINE.md)
- [API contract](API_CONTRACTS.md), [database schema](DATABASE_SCHEMA.md) and [Kipps boundary](KIPPS_INTEGRATION_CONTRACT.md)
- [Kipps integration evidence](integrations/kipps/KIPPS_INTEGRATION.md)

## Sections to complete before submission

1. **Quick start and configuration.** Add tested local setup, migrations, demo fixture loading, health check and worker commands when merged.
2. **API examples.** Add representative requests and responses once the merged commands are runnable. Customer-scoped WhatsApp examples require verified sender binding.
3. **Deployment and demo.** Add tested deployment steps, the recording and the evidence for both follow-up deliveries, CRM synchronization and escalation.
4. **Scope and limitations.** Identify live integration coverage and label any simulated or unverified steps.
