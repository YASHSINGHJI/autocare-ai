# Service advisor UI

Run the local fixture workspace from the repository root.

```powershell
python -m http.server 8765 --bind 127.0.0.1 --directory advisor_ui
```

Open [the local service desk](http://127.0.0.1:8765/). It uses synthetic records, and changes reset when you reload.

1. Open Avery Demo and review the complaint, history and current appointment. Enter a service summary and choose **Mark service complete**. The appointment becomes **Completed** and the complaint moves to **Awaiting confirmation**.
2. Open Kiran Demo from **Pending escalations**. Review the completed appointment and failed repair, then choose **Acknowledge case**. The case leaves the pending queue and stays **Escalated**.

## Staff API

Use the local staff API from backend commit `a09ab82` or later. With Docker Desktop running, start from the backend worktree and use its existing virtual environment. Follow **Staff API with PostgreSQL** in the backend README to prepare distinct tokens for two synthetic customers and a staff advisor before starting the API.

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File backend/start-local.ps1 -Port 8000 -CopyStaffToken
```

Serve the advisor UI on port 8765 using the command above and open [the live service desk](http://127.0.0.1:8765/?mode=api). Paste the local staff token and select **Connect to staff API**. The page keeps it in memory until reload and sends it only to the loopback API on port 8000. Clear the clipboard after pasting.

1. In the [backend Swagger UI](http://127.0.0.1:8000/docs), use synthetic customer credentials to create, classify and book a complaint. Authorize as staff and check in its booked appointment.
2. In the service desk, open that complaint by UUID, enter a summary and select **Mark service complete**. Expect **Awaiting confirmation** and **Completed**.
3. With a second synthetic customer, create a complaint and classify it with a safety flag. Refresh the service desk, select the pending case and choose **Acknowledge case**. The case remains **Escalated** and leaves the pending queue. Refresh again to read the queue from the backend.

The [approved HTTP contract](../API_CONTRACTS.md) supplies complaint lookup, pending handoffs, service completion and acknowledgement. The UI sends the current case version and an idempotency key for each mutation. A conflict refreshes the case and queue for review. Live appointment display uses the case lifecycle and available handoff context. Complaint history is available in fixture mode.

## Verification

```powershell
git fetch origin main
git rebase origin/main
node --check advisor_ui/app.mjs
node --test advisor_ui/service.test.mjs
git diff --check origin/main...HEAD
git show --name-status --oneline HEAD
```

The Node tests cover fixture behavior, staff request paths and credentials, and the command headers and payloads.
