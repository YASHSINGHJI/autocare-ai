# Service advisor UI

Run the local fixture workspace from the repository root.

```powershell
python -m http.server 8765 --bind 127.0.0.1 --directory advisor_ui
```

Open [the local service desk](http://127.0.0.1:8765/). It uses synthetic records, and changes reset when you reload.

1. Open Avery Demo and review the complaint, history and current appointment. Enter a service summary and choose **Mark service complete**. The appointment becomes **Completed** and the complaint moves to **Awaiting confirmation**.
2. Open Kiran Demo from **Pending escalations**. Review the completed appointment and failed repair, then choose **Acknowledge case**. The case leaves the pending queue and stays **Escalated**.

## Staff API

Serve this UI on the same origin as a separately authenticated staff API and open it with `?mode=api`. The browser uses the existing same-origin staff session. Staff sign-in and serving the UI alongside the API still need integration. The UI includes no embedded staff credentials.

The [approved HTTP contract](../API_CONTRACTS.md) supports complaint lookup by UUID, pending handoffs, service completion and acknowledgement. The UI sends the current case version and an idempotency key for each mutation. A conflict refreshes the case and queue for review. An API error is shown in the UI and fixture data stays disabled.

The API lookup loads one case by UUID. Appointment display uses the case's appointment ID and lifecycle state, and uses pending handoff appointment context when available. A general complaint list, detailed booking lookup and complaint history are fixture views until the contract provides corresponding read endpoints. The pending-queue adapter expects an array with a nested `case` and optional `appointment` context. Check that JSON shape when the backend is available.

## Verification

```powershell
git fetch origin main
git rebase origin/main
node --check advisor_ui/app.mjs
node --test advisor_ui/service.test.mjs
git diff --check origin/main...HEAD
git show --name-status --oneline HEAD
```

The branch was already current with `origin/main` and had no merge conflicts. All five advisor tests passed. The browser rehearsal exercised service completion, appointment status, complaint history, the pending escalation list and acknowledgement. The staff API request test uses a stand-in HTTP response. Live staff authentication and persistence remain unverified.

This change adds `index.html`, `advisor.css`, `app.mjs`, `service.mjs`, `service.test.mjs` and this guide under `advisor_ui/`.
