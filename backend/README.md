# AutoCare backend

Run from the backend worktree in PowerShell with Docker Desktop running.

```powershell
Set-Location 'C:\Users\BIT\Desktop\autocare-forge'
python -m venv .venv
.venv\Scripts\python -m pip install -r backend/requirements.txt pytest httpx
powershell -NoProfile -ExecutionPolicy RemoteSigned -File backend/start-local.ps1 -Port 8000 -CopyToken -RunTests
```

The launcher starts a disposable PostgreSQL 16 database, applies migration `0001`, checks for schema drift, seeds two synthetic owners and vehicles, and executes the backend tests. It starts FastAPI using a separate runtime database role. The terminal shows the first fixture date and the script copies the local bearer token to your clipboard.

From a second PowerShell window, check the database and open Swagger.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Start-Process 'http://127.0.0.1:8000/docs'
```

Expect HTTP 200 with `{"status":"ok","database":"ok"}` and the AutoCare AI Swagger UI. Choose **Authorize** and paste the token. Run these operations in order.

| Operation | Input | Expected result |
|---|---|---|
| `POST /v1/complaints` | Key `demo-create`. Body `{"vehicle_id":"00000000-0000-4000-8000-000000000101","description":"Synthetic engine noise","language":"en"}` | 201, `RECEIVED`, version 1. Copy the case ID. |
| `POST /v1/complaints/{id}/classify` | Key `demo-classify`, your case ID. Body `{"category":"mechanical","safety_flag":false,"assessment":"clear","expected_version":1}` | 200, `CLASSIFIED`, version 2. |
| `GET /v1/slots` | Your case ID as `complaint_id` and the printed first slot date as `date`. | 200, available slots with UTC times. Copy a slot ID. |
| `POST /v1/complaints/{id}/book` | Key `demo-book`, your case ID. Body `{"slot_id":"YOUR_SLOT_UUID","expected_version":2}`. | 200, `BOOKED`, version 3, workflow revision 1 and an appointment ID. |
| Repeat the booking POST | Same case, key and body. | 200, the same appointment ID and version. |
| `GET /v1/complaints/{id}` | Your case ID. | 200, the persisted booking. |

The demo uses one bay, 30-minute slots, and the configured service timezone, which defaults to Asia/Kolkata. Use unique keys for different commands. Changing the payload for an existing key or trying to book an occupied slot returns 409. A safety flag or uncertain assessment creates an escalation with a pending local handoff.

`backend.main:app` uses `DATABASE_URL` and refuses customer commands until a verified principal binder is wired in. The separate fixture launcher requires loopback clients, a loopback fixture database, and explicit synthetic bearer credentials. The person running the fixture test selects the slot directly. Verified customer confirmation belongs to the agent adapter.

The booking transaction persists the appointment, case history, receipt and queued reminder together. The worker, WhatsApp delivery and additional lifecycle endpoints are outside this slice. To stop the disposable PostgreSQL instance, use `docker stop` with the exact container name printed by the launcher.

The verification run used `alembic -c migrations/alembic.ini downgrade base`, `upgrade head`, and `check` on a disposable database, followed by `python -m pytest -q backend` with `AUTOCARE_RUN_POSTGRES_TESTS=1`. All five tests passed, including the two-customer booking race. A live HTTP run advanced from `RECEIVED` to `CLASSIFIED` to `BOOKED`, replayed the booking, and read it back from PostgreSQL. The database contained one appointment and one reminder for that booking.

Run `git show --name-status --oneline HEAD` on `feat/backend` to see the exact backend and migration paths changed in the commit.
