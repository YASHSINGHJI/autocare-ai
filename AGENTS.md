# Working agreement

Abhinav is the sole human developer, contract approver and merger. ATLAS owns shared architecture and configuration, FORGE backend and migrations, NEXUS Kipps integration, SENTINEL tests, and PIXEL product docs, demo and optional advisor interface. [Exact path boundaries](DIRECTORY_OWNERSHIP.md) apply to all edits.

Branch from reviewed main using arch/<scope>, feat/<scope>, test/<scope>, docs/<scope> or fix/<scope>. Keep each PR in one owner's area; coordinate cross-boundary changes through ATLAS. Propose contract changes in a separate architecture PR for Abhinav before dependent implementation. Rebase dependent branches after their prerequisite merges. Include affected contracts, acceptance evidence and any unverified assumptions in each PR. Only Abhinav merges to main. Never commit secrets or real customer records.

During bootstrap NEXUS may verify capabilities independently; implementation starts after scaffold review and merge. Record evidence using synthetic contacts and redacted artifacts. Keep the optional advisor interface to completion and acknowledgement.
