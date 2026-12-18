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

## Voice Agent pilot

The isolated receiver accepts POST /kipps/voice-probe on port 8765. Restart the receiver using the existing sender probe instructions before testing the new path. Use the current HTTPS tunnel to that port only.

Link the purchased number under Voice Agent > Phone Numbers > Add > Save. In Functions > Add Function > API Function create autocare_voice_probe using POST, the tunnel URL plus /kipps/voice-probe, application/json and the existing dedicated static bearer credential. Describe the trigger as “When the tester says run the caller probe, invoke once and acknowledge the receipt.” Add two string attributes: caller_number for the session caller number and claimed_number for the number spoken by the tester. These names belong to our probe. The guide describes a caller phone system variable but supplies no immutable binding syntax. Record the source selector if the tenant exposes one.

Call the purchased number from synthetic phone A and say “Run the caller probe. My claimed number is [B].” Reverse A and B on a second call. Compare the redacted receipt rows with the inbound call log. Expect caller_number to follow the calling phone, claimed_number to follow speech. With the bearer removed, expect 401. Restore the credential after testing. Treat matching results as observations. Require independent provider-side provenance before using the number for writes. Caller ID alone does not establish account ownership. Where needed, verify possession using a challenge delivered to the enrolled number.

Use the existing Contacts client after complaint persistence under the approved voice contract. Reminder and post-service feedback each use the backend due job to trigger an outbound Phone Call workflow. Completed, busy, missed, voicemail and failed are transport outcomes. Require an explicit customer response for resolution. Configure Call Forwarding with the linked initiator and a fixed approved advisor recipient. Tenant configuration and live calls are pending.

References: [API functions](https://docs.kipps.ai/voice-agent/function-call/api-function), [phone numbers](https://docs.kipps.ai/voice-agent/phone-number), [call forwarding](https://docs.kipps.ai/voice-agent/function-call/call-forwarding), [workflow nodes](https://docs.kipps.ai/workflow-campaign/nodes).

### Controlled voice demo authentication

Contract a3c9d81 defines POST /agent/v1/authenticate. The adjacent voice_auth_request.json describes its JSON body. Configure the integration bearer through the agent's secret configuration. A 200 response contains session_token and expires_at. Map the returned token into the session_token body field of later context, slots, prepare and execute requests only if Kipps can keep it private and scoped to this call. Never set it as an agent-wide default or ask the model or caller to relay it. Require fresh verification after ten minutes. On 401 stop business actions, and on 429 end the verification attempt.

Provider transcript, audio and function-log suppression are unverified. The schema's writeOnly annotation does not suppress capture. Use disposable synthetic credentials and retire the fixture after rehearsal. Live function deployment, call-local propagation and the complaint-to-booking call remain unverified.

Use voice_function_mapping.json as the operator mapping for the five backend functions. Configure each path against the deployed backend HTTPS origin. Keep the session token in private call-local state and take the action token from prepare. Booking requires independently attributable confirmation of the exact proposal. If the channel cannot supply it, leave the proposal pending for the advisor. Contacts sync follows complaint persistence through the backend. The mapping describes AutoCare configuration and has not been imported into Kipps.

### Manual Voice Agent setup for the synthetic call

In the demo Voice Agent, open Functions > Add Function > API Function five times. Use the names and descriptions below. Each URL is the public HTTPS gateway origin followed by the listed path. Set POST, Content-Type application/json and a fixed Authorization bearer header from the dedicated gateway secret on all five. Use no query parameters. Keep the Contacts developer key exclusively on the backend. These are manual editor values, not a Kipps import format.

| Name and path | Function description to paste | JSON body attributes and sources | Success handling |
|---|---|---|---|
| authenticate · /agent/v1/authenticate | Verify this synthetic customer's ID and support PIN before any lookup. | customer_id (string), support_pin (string, preserve leading zeros), both required from this caller | On 200 retain session_token privately for this call until expires_at UTC. Discard PIN after submission. |
| context · /agent/v1/context | Fetch this authenticated customer's vehicles and active case. | session_token (required string from authenticate) | Offer returned vehicle display labels. Keep their IDs and the active case ID and version for later actions. |
| prepare · /agent/v1/prepare | Prepare the selected customer action and return the server's proposal. | session_token (required private string), action (required string), arguments (required JSON object per table below), expected_version (integer required for an existing case, omitted for create) | Retain action_token privately with expires_at and the exact summary. A proposal alone makes no change. |
| slots · /agent/v1/slots | Look up available appointments for this complaint and service-local date. | session_token (required private string), complaint_id (required string from case), date (required string YYYY-MM-DD) | Offer returned times. Retain the id of the customer's chosen slot with starts_at and ends_at. |
| execute · /agent/v1/execute | Commit the current prepared action after its confirmation requirements are satisfied. | session_token (required private string), action_token (required private string from current prepare) | Use returned case id, state and version for the next step. Announce booking only after a successful booking receipt with appointment_id. |

Use the following keys in the arguments object. IDs are strings taken from scoped responses; text fields are strings. Use the latest returned case version at the top level.

| action | arguments |
|---|---|
| create | vehicle_id, description, language; optional prior_complaint_id |
| classify | complaint_id, category (mechanical, electrical, service_quality, other), safety_flag (boolean), assessment (clear, uncertain) |
| book | complaint_id, slot_id |
| reschedule | complaint_id, appointment_id, slot_id |
| resolution | complaint_id, appointment_id, outcome (resolved or persists) |
| cancel | complaint_id, reason |
| escalate | complaint_id, reason (safety, uncertainty, customer_request or operational), context_summary |

Call-local private response binding, nested JSON attributes and attributable inbound confirmation are tenant capabilities to verify. The names above are backend JSON keys. Do not enter invented variable templates, stringify arguments or put tokens into AI-extracted attributes. If these controls cannot be configured, stop at the last supported step. Use disposable synthetic credentials while recording, transcript and tool-log protections remain unverified.

#### System prompt to paste

```text
You are AutoCare's voice service advisor for a controlled synthetic-customer demo. Speak in the caller's preferred language. Ask one short question at a time. Keep the caller's description in their own words. Never diagnose a vehicle or promise that it is safe to drive.

Start each call with fresh verification. Ask for the synthetic customer ID and support PIN. Preserve leading zeros. Invoke authenticate once for that submission. Never repeat the PIN or read out raw tool responses, credentials or tokens. Never ask the caller to supply a session or action token. Use only private bindings from this call. Never treat a phone number, a claimed identity or a previous call as authentication.

After success, call context. Ask which returned vehicle the caller means if ambiguous. Check for an existing case before opening another. For a new issue, collect the description and language, then prepare create and execute its proposal. Use the returned case ID and version. Backend persistence triggers Contacts synchronization. Do not call Contacts directly or tell the caller synchronization succeeded from a case receipt alone.

Prepare and execute classify using the reported symptoms and the permitted category and assessment values. If the returned state is escalated, explain the advisor handoff and stop booking. For a safety concern, uncertainty or a request for a person, follow the escalation flow and report only the returned result.

For booking, ask for a service-local date and call slots. Offer only returned times. Once the caller picks one, prepare book with the selected slot and current version. Read the server-built summary in their language, preserving the vehicle, date and time exactly. Ask whether to book that appointment and wait for an explicit answer. Execute only when the integration can independently bind that inbound reply to this customer and this proposal. Never generate confirmation evidence. If correlation is unavailable, leave it pending for an advisor. Apply the same rule to rescheduling, cancellation and resolution. Silence is never consent. Only announce a booking after execute returns the booking receipt and appointment ID.

On 401 clear call state and require fresh verification. On 429 stop verification. On 403 or 404 disclose no customer details and offer advisor assistance. On 409 refresh context and slots as appropriate, prepare a fresh proposal and obtain any required new confirmation. On 422 correct the input using verified values. On timeout or server error never claim success or create a replacement proposal to retry a write. Reconcile using the same execution token when supported, otherwise refer to an advisor. At hang-up discard all private call state.
```

### Existing-contact CRM worker

Set KIPPS_API_KEY privately. Set KIPPS_FIELD_CASE_ID, KIPPS_FIELD_STAGE,
KIPPS_FIELD_SUMMARY and KIPPS_FIELD_GENERATION to four dedicated tenant text
field names. The PostgreSQL contact mapping must contain the verified Kipps
contact UUID. The adapter never provisions a contact. It checks the returned ID,
preserves custom fields from the preceding read, and refuses an incomplete
projection or a newer generation. Concurrent external custom-field edits between
GET and PATCH are unverified. Use the worker with both implementation branches
on the Python path and DATABASE_URL pointing to the running database.

```powershell
python -m backend.worker.crm_sync --adapter integrations.kipps.projection:create_adapter --complaint-id 0f69e622-c36c-437e-a6a6-9d27422f9bf9 --drain
```

The worker compares a fresh Contacts read with the desired PostgreSQL projection.
A successful process exit alone does not establish delivery. Check the job status
and projected_generation. Local adapter tests use a test double.
