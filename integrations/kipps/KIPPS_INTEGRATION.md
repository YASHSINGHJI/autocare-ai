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

## Running the Contacts client

From the repository root, import `KippsClient` from `integrations.kipps.client`. Supply the tenant key through the process environment (`KIPPS_API_KEY`) or a secret manager at construction. Python's standard library handles HTTPS. Each connection uses a 10-second socket timeout by default. Reads make up to three attempts on transient errors, respecting Retry-After up to five seconds. Longer waits are returned to the caller. Writes make one attempt. If KippsError.ambiguous is true, reconcile before attempting another write.

On 15 December 2026 the new client passed all six live checks against the hackathon tenant, including contact surname and tag name readback. Tests used a synthetic contact and tag. Each live run creates persistent fixtures. A phone collision may fail the run.

```powershell
Set-Location 'C:\Users\BIT\Desktop\autocare-nexus'
python -B -m unittest integrations.kipps.test_client -v
# With the tenant key already supplied securely to this process:
python -B -m integrations.kipps.smoke
```

## Check trusted WhatsApp sender identity in the dashboard

1. Open the test WhatsApp Agent's API function editor. Configure a fixed POST to a private HTTPS receiver you control. Use a dedicated inbound test credential. Configure a model argument for a claimed number. Have the receiver authenticate before processing and record only redacted field names, provenance and match results. The receiver must have no customer actions.
2. Look for a platform-supplied sender or channel identifier independent of the function arguments. Record its documented source and how the receiver authenticates it. If the editor or request exposes only conversation arguments, record **unverified** and stop.
3. Send a message from consenting test phone A claiming to be synthetic number B. Invoke the function. Repeat from test phone B claiming A. Compare the received trusted value with the actual sending account on each run. The claimed number must never replace that value. Dashboard preview alone cannot prove WhatsApp provenance.
4. Remove the test credential and repeat. Expect rejection at the receiver. Restore the test configuration. Keep redacted captures showing the two matches and the rejection. If any check fails or provenance is unclear, leave customer-scoped agent calls disabled. Reply correlation and stable retry identity require separate evidence.

The isolated [sender probe and PowerShell runbook](SENDER_PROBE.md) is implemented. Local HTTP returned 401 without authentication, 200 with a synthetic claim and 404 on /docs. WhatsApp transport and platform sender provenance await tenant evidence.
