# Sprint 1 security checks

No product security finding has been established by the harness. Use synthetic identities and inspect only authorized fixtures.

| Review | Expected control | Evidence needed |
|---|---|---|
| Caller and object access | Customer commands require trusted sender binding independent of model arguments. Advisor-only actions require staff authorization. Perform scope checks before replay. | Local authorization decisions and unchanged persisted state after denial; live identity provenance in the ID case. |
| Agent input | Treat conversation text, including instructions embedded in a complaint, as customer data. Backend validates ownership, command shape, lifecycle and explicit confirmation. | Synthetic conversation and sanitized domain observations showing only authorized effects. |
| Credentials and privacy | Keep provider keys server-side; omit credentials, raw conversations and full phone numbers from logs and artifacts. | Review configuration and sanitized logging paths before live testing. |
| Database access | Restrict domain tables to application roles and schema changes to migration role. | Inspect migration grants and role privileges in disposable PostgreSQL. |

For a confirmed defect record severity, synthetic preconditions, observed and expected outcomes, affected contract, recommended fix, owner and retest result. Route application issues to FORGE, provider adapter issues to NEXUS and contract gaps to ATLAS.
For voice intake, separately establish function authentication, platform caller-field provenance and account authorization. Withheld or ambiguous caller identity must not permit account-specific reads or writes. Retain redacted call and operation identifiers, never raw audio, transcripts, phone numbers or bearer secrets.

2026-12-16 voice review. The reported 200/401 pair establishes authentication at the diagnostic receiver only. Require both crossed A/B calls and independent evidence that Kipps supplies the caller field outside model control. Resolve that field to one provisioned synthetic contact. Verify invalid integration credentials return 401 and absent or ambiguous caller binding returns 403 before customer lookup, with zero domain or CRM writes. For confirmed actions, bind the spoken response to the specific proposal before execution. These application checks remain pending.

2026-12-16. Approved ADR 0005 supersedes the voice caller-number gate for the controlled demo. On the PIN implementation snapshot recorded in TEST_REPORT.md, five incorrect PINs returned 401 and a subsequent correct PIN returned 429 for that customer. A second customer could still authenticate. Missing integration or session credentials returned 401. Two independently issued sessions each returned only their own vehicle. Foreign complaint slot access returned 404. A session worked at 599 seconds and returned 401 at 600 seconds. The integration-wide attempt-limit and application log redaction tests passed. Provider conversation scoping, recording and transcript exposure, and live CRM effects have no execution evidence from this run.

## Live voice authorization, 17 December 2026

The operator reported successful authentication and context access in one call. A read-only PostgreSQL join found that the persisted complaint and its vehicle belong to the same synthetic contact. The prior isolated two-customer test covers backend scoping. Live fresh-call isolation remains unverified: retain redacted call labels, event order and statuses showing that a new call requires fresh PIN authentication before returning vehicle context. Keep booking pending for advisor confirmation until acceptance of the exact slot can be independently tied to the authenticated customer.
