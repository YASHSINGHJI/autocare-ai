# Kipps capability matrix

Evidence as of 14 December 2026. The public [OpenAPI export](https://backend.kipps.ai/api/schema/) returned HTTP 200 with OpenAPI 3.0.3 and API version 1.0.0 (v1). Paths below are relative to https://backend.kipps.ai. The [earlier tenant check](KIPPS_INTEGRATION.md) used one synthetic contact. This run added one synthetic tag. Neither run sent a WhatsApp message.

## Contacts

For the paths below, C denotes /api/v1/contacts. The schema declares an API key in the Authorization header. The tenant accepted `Authorization: Api-Key <redacted>`. The earlier custom-fields GET returned 401 without it and 200 with it.

| Capability | Published method and path | Tenant evidence |
|---|---|---|
| Create and list contacts | POST and GET C/contacts/ | Synthetic create returned 201. Listing and its pagination are outside the recorded test. |
| Read and update a contact | GET, PATCH and PUT C/contacts/{id}/ | PATCH and GET returned 200. Updated surname matched. PUT remains untested. |
| Contact deletion | No DELETE operation on C/contacts/{id}/ | Unsupported by the published contact resource. No destructive probe. |
| Look up by phone | GET C/view-details/{phone_number}/ | Documented only. A successful lookup cannot establish control of the phone. |
| Custom field definitions | GET, POST C/custom-fields/ and GET, PATCH, PUT C/custom-fields/{id}/ | Authenticated collection read verified. Contact writes accepted two text values keyed by field name in custom_fields. Stage and summary matched on readback at RECEIVED and CLASSIFIED. Other types and concurrent updates remain open. |
| Tag definitions | GET, POST C/tags/ and GET, PATCH, PUT C/tags/{id}/ | Collection GET 200. Synthetic POST 201 and detail GET 200. Name matched exactly. Tag rename untested. |
| Tag assignment | PATCH C/contacts/{id}/ | Schema specifies tags as an array of tag names. Attachment, removal and preservation of existing tags need a synthetic-contact readback. |

Redacted tag exchange, showing only observed fields. The same placeholder represents the same value on each line.

```http
POST /api/v1/contacts/tags/
Authorization: Api-Key <redacted>
Content-Type: application/json

{"name":"<synthetic-tag>"}

HTTP 201
{"id":"<redacted>","name":"<synthetic-tag>","created_at":"<redacted>","updated_at":"<redacted>"}
```

## WhatsApp Agent and replay

| Capability | Documented behavior | Experimental status and contract consequence |
|---|---|---|
| Caller authentication | The function editor accepts configured headers for API key, Bearer or Basic authentication. Redirect-based OAuth is explicitly unsupported. | No authenticated capture at an AutoCare-controlled receiver. Use a separate agent credential. A caller credential alone identifies no customer. |
| Payload and identity | The agent extracts configured arguments from conversation. Kipps describes using the session phone for message routing. | No platform-authenticated sender field, header or signature was observed at an external receiver. Treat supplied contact IDs and phone arguments as untrusted. Keep customer-scoped reads and writes disabled until binding is demonstrated. |
| URL, headers and query | Editor takes a full URL and HTTP method. Guide illustrates an order ID in a URL. | Fixed POST is documented. Interpolation syntax and runtime behavior for path, query and header values are unverified. Keep them optional in the adapter contract. |
| Invocation identity | OpenAPI operation names describe endpoint definitions. | Stable per-action IDs, message IDs on external calls, retry metadata and duplicate-delivery guarantees remain unverified. Require replay evidence before relying on provider IDs. An ID generated afresh on every arrival cannot deduplicate retries. |

The built-in browser could not reconnect to the tenant. No agent request or retry was captured. To clear the identity gate, use a controlled receiver and consenting test sender. Compare the bound sender with a different synthetic phone supplied in the conversation. Record which fields come from configuration, the platform and the model. Compare two distinct actions and a retry of the same action, then check rejection when caller authentication is absent. Redact values before retaining the capture. [WhatsApp API function guide](https://docs.kipps.ai/whatsapp-agents/whatsapp-ai-agent/function-call/api-function)

## Workflows, delivery and handoff

| Capability | Published operation or guide | Live status |
|---|---|---|
| Trigger a workflow | POST /campaign/webhook/{campaign_uuid}/{node_id}/inbound/ accepts a contact object or batch. The export also lists POST /campaign/webhook/{campaign_uuid}/inbound/. | Tenant trigger credentials, accepted response and execution correlation remain untested. Use the URL and settings of the authorized test node. |
| Send a template | POST /integrations/external/whatsapp/send-template/ and POST /integrations/whatsapp-agent/send-template/ appear in the schema. The workflow template node requires an active campaign, approved template and credits. | Reminder and post-service confirmation each require an opted-in test destination and separate delivery evidence. Neither has a delivery receipt. |
| Reconcile outcomes | GET /campaign/leads/{uuid}/workflow-status/ and GET /campaign/whatsapp-status/{campaign_uuid}/ appear in the export. | Per-message delivery correlation and lookup after a timeout remain unverified. Preserve UNKNOWN after ambiguous submission. |
| Native handoff | Built-in assignment can route a conversation to a teammate for manual replies. | No recorded customer view, advisor assignment, context transfer, suppression or explicit handback. Keep escalation durable until advisor acknowledgement and release. |

[Workflow trigger](https://docs.kipps.ai/workflow-campaign/nodes/api-or-webhook-trigger-node) · [WhatsApp template node](https://docs.kipps.ai/workflow-campaign/nodes/whatsapp-template-node) · [Built-in handoff functions](https://docs.kipps.ai/whatsapp-agents/whatsapp-ai-agent/function-call/built-in-functions)
