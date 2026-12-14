# Kipps capability matrix

14 December 2026. Live hackathon tenant checks used one synthetic contact. No WhatsApp messages were sent.

| Capability | Documented evidence | Tenant evidence and remaining checks |
|---|---|---|
| Authenticated agent call | [WhatsApp Agent functions](https://docs.kipps.ai/whatsapp-agents/whatsapp-ai-agent/function-call/built-in-functions) can call a REST API. The CRM API separately declares an API key in the Authorization header. | Demonstrate an authenticated agent request to an authorized test receiver and rejection with the credential omitted. Agent-originated authentication remains untested. The [API function guide](https://docs.kipps.ai/whatsapp-agents/whatsapp-ai-agent/function-call/api-function) documents configurable authentication headers. |
| Contact creation and update | The [OpenAPI schema](https://backend.kipps.ai/api/schema/) lists the contact collection and GET, PATCH and PUT on an individual contact. | Verified. POST returned 201. PATCH by ID and GET returned 200. The updated last name matched on readback. |
| Custom fields | The schema lists the custom-fields collection and individual field resource. | Verified for two text values keyed by field name in custom_fields. Both values matched on readback. Other field types remain untested. |
| Stage synchronization | Proposed AutoCare mapping uses CRM custom fields for stage and summary. PostgreSQL owns transitions. | Verified CRM writes and readbacks for RECEIVED followed by CLASSIFIED, each with its matching synthetic summary. Post-commit dispatch, replay protection and preference preservation still require integrated tests. |
| Template delivery | The [template node](https://docs.kipps.ai/workflow-campaign/nodes/whatsapp-template-node) requires an active workflow, an approved template and credits. It observes message status for up to ten minutes. | Capture delivery evidence for each template on a consenting test number. A send acknowledgement alone leaves delivery unverified. |
| Native human handoff | The [human assignment function](https://docs.kipps.ai/whatsapp-agents/whatsapp-ai-agent/function-call/built-in-functions) assigns a teammate and enables manual replies. | Observe human ownership and suppression of agent replies, then test explicit resumption. |

Webhook signatures, stable event IDs, rate limits, provider retry guarantees and programmatic receipt lookup remain unverified.

## CRM authentication

Use the tenant developer key server-side as `Authorization: Api-Key <key>`. GET on the custom-fields collection returned 401 without credentials and 200 using this format. This checks calls into Contacts. The WhatsApp Agent needs a separate credential for calls to AutoCare. [Developer API key guide](https://docs.kipps.ai/developer-api)

See the [Sprint 1 capability matrix](CAPABILITY_MATRIX.md) for the schema revision, exact paths, synthetic tag results and WhatsApp contract gates.
