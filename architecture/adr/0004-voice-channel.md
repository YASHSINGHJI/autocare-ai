# ADR 0004. Voice channel for the AutoCare MVP

Proposed for Abhinav's contract approval. The organisers approved voice as the competition channel. This proposal changes the transport provisions of ARCHITECTURE.md, API_CONTRACTS.md and KIPPS_INTEGRATION_CONTRACT.md. Provider capabilities below are acceptance conditions pending tenant evidence.

| Boundary | Proposed contract |
|---|---|
| Inbound agent functions | Use the existing fixed context, slots, prepare and execute routes. Authenticate the integration separately from the caller. Require provider-controlled inbound caller metadata mapped to one provisioned synthetic contact. Ignore spoken numbers and model arguments for identity. A missing, withheld or ambiguous caller binding returns 403 before lookup. Caller ID alone is insufficient proof of personal identity for production. |
| Customer confirmation | Read the existing proposal summary aloud in the customer's language. For operations requiring confirmation, require independently attributable evidence of the customer's response bound to that proposal. A call ID alone identifies a conversation, not the confirmed action. If reply correlation is unavailable, hand off. |
| Follow-ups | Dispatch the existing REMIND and CONFIRM jobs as a reminder call and a post-service feedback call. Check voice-specific permission, verified destination and language at dispatch. Retain appointment guards, suppression, leases and replay rules. Provider acceptance means ACCEPTED. Mark DELIVERED only with correlated evidence that the intended prompt reached the customer. Ringing, voicemail, no answer or an ambiguous disconnect cannot establish delivery or resolution. Reconcile uncertain submissions before any retry. Only explicit, attributable customer feedback can close or reopen the case. |
| Human transfer | Commit escalation and the advisor queue entry before requesting forwarding to a configured advisor destination. Track the transfer result independently. A dial attempt, disconnect or successful connection cannot acknowledge or release the case. A failed or unknown transfer leaves it available for advisor pickup. |

No complaint states, migrations, HTTP routes, CRM projection fields or advisor UI changes are required by this proposal.

## First live acceptance

Use two provisioned synthetic callers. Each calls the dedicated test number and claims the other's number aloud. Record redacted evidence that the bound caller follows the originating line on both calls and that the platform controls the binding independently of model arguments. Missing integration credentials must return 401. An unbound caller must cause no customer read or write. Until provenance is demonstrated, expose only the isolated probe.

Then trace one authenticated inbound call through prepare and execute to a single persisted complaint ID. Replay execute and confirm the same receipt. Read back RECEIVED and the case ID on the bound synthetic contact through the existing Contacts client. Record opaque references only. Keep staff APIs private.
