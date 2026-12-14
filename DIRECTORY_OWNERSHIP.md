# Directory ownership

| Logical owner | Exclusive paths |
|---|---|
| ATLAS | Root files except README.md, architecture/, .github/ |
| FORGE | backend/, migrations/ |
| NEXUS | integrations/kipps/ |
| SENTINEL | tests/ |
| PIXEL | README.md, docs/, demo/, advisor_ui/ |

Abhinav owns every path on GitHub. These logical boundaries assign work to assistants. ATLAS creates the initial empty directories for handoff. A new top-level area requires an ownership decision.

## Bootstrap tree

```text
autocare-ai/
  .github/CODEOWNERS
  .env.example
  .gitignore
  AGENTS.md
  API_CONTRACTS.md
  ARCHITECTURE.md
  DATABASE_SCHEMA.md
  DIRECTORY_OWNERSHIP.md
  KIPPS_INTEGRATION_CONTRACT.md
  README.md
  STATE_MACHINE.md
  TASKS.md
  architecture/adr/
    0001-runtime-and-authority.md
    0002-revisions-and-handoff.md
  backend/
    api/
    domain/
    persistence/
    worker/
  migrations/
  integrations/kipps/
  tests/
  docs/
  demo/
  advisor_ui/
```

Each otherwise empty leaf directory contains a tracked .gitkeep. Runtime modules, dependencies and migrations arrive in their owners' implementation PRs.
