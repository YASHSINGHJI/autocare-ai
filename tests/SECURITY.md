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
