# AutoCare backend

Run from the backend worktree in PowerShell with Docker Desktop running.

```powershell
Set-Location 'C:\Users\BIT\Desktop\autocare-forge'
python -m venv .venv
.venv\Scripts\python -m pip install -r backend/requirements.txt pytest httpx
powershell -NoProfile -ExecutionPolicy RemoteSigned -File backend/start-local.ps1 -Port 8000 -CopyToken -RunTests
```

The launcher starts a disposable PostgreSQL 16 database, applies migration `0001`, checks for schema drift, executes the backend tests, clears the test data, and seeds two synthetic owners and vehicles. It starts FastAPI using a separate runtime database role. The terminal shows the first fixture date and the script copies the local bearer token to your clipboard.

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

The booking transaction persists the appointment, case history, receipt and queued reminder together. The worker and WhatsApp delivery are outside this slice. To stop the disposable PostgreSQL instance, use `docker stop` with the exact container name printed by the launcher.

The verification run used `alembic -c migrations/alembic.ini downgrade base`, `upgrade head`, and `check` on a disposable database, followed by `python -m pytest -q backend` with `AUTOCARE_RUN_POSTGRES_TESTS=1`. All five tests passed, including the two-customer booking race. A live HTTP run advanced from `RECEIVED` to `CLASSIFIED` to `BOOKED`, replayed the booking, and read it back from PostgreSQL. The database contained one appointment and one reminder for that booking.

Run `git show --name-status --oneline HEAD` on `feat/backend` to see the exact backend and migration paths changed in the commit.

## Staff API with PostgreSQL

With Docker Desktop running, open two PowerShell windows. Prepare credentials in the first window.

```powershell
Set-Location 'C:\Users\BIT\Desktop\autocare-forge'
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend/requirements.txt pytest httpx
$env:AUTOCARE_LOCAL_TOKEN = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
$env:AUTOCARE_LOCAL_SECOND_TOKEN = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
$env:AUTOCARE_LOCAL_STAFF_TOKEN = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
Set-Clipboard -Value $env:AUTOCARE_LOCAL_STAFF_TOKEN
```

In the second window, run `$staffToken = Get-Clipboard -Raw`. In the first window, run `Set-Clipboard -Value $env:AUTOCARE_LOCAL_SECOND_TOKEN`. In the second window, run `$secondCustomerToken = Get-Clipboard -Raw` and `Set-Clipboard -Value ''`.

Start the API in the first window.

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File backend/start-local.ps1 -Port 8000 -CopyToken -RunTests
```

Expect PostgreSQL migration and fixture setup, backend tests, and Uvicorn at `http://127.0.0.1:8000`. In the second window, run `Start-Process 'http://127.0.0.1:8000/docs'`. Use **Authorize** with the first customer's token already on the clipboard and follow the customer booking table above.

After booking, run `Set-Clipboard -Value $staffToken` in the second window. In Swagger, sign out of the previous authorization and paste the new token into the same Bearer field. Clear the clipboard with `Set-Clipboard -Value ''`. A staff-only test can use `-CopyStaffToken` in place of `-CopyToken`.

| Staff action | Input | Expected result |
|---|---|---|
| `GET /v1/complaints/{id}` | The booked complaint ID | `BOOKED`, version 3, current appointment ID |
| `POST /v1/complaints/{id}/check-in` | Key `staff-check-in`. Body `{"appointment_id":"YOUR_APPOINTMENT_UUID","expected_version":3}` | `IN_SERVICE`, version 4 |
| `POST /v1/complaints/{id}/complete-service` | Key `staff-complete`. Body `{"appointment_id":"YOUR_APPOINTMENT_UUID","expected_version":4,"summary":"Synthetic service complete"}` | `AWAITING_CONFIRMATION`, version 5. The appointment becomes `COMPLETED`, and one immediate `CONFIRM` job is queued in the same transaction. |
| Retry completion | Same key and body | Same response and version, with one confirmation job |
| `GET /v1/handoffs?status=PENDING` | Staff credential | Array of `{case, language, reason, summary, appointment}`. `appointment` is null or `{id, status, starts_at, ends_at}`. |
| `POST /v1/complaints/{id}/acknowledge` | ID and current version from a pending handoff. Key `staff-ack`, body `{"expected_version":2}` for a freshly escalated complaint. | `ESCALATED`, version 3. The handoff records the advisor and leaves the pending queue. |

To create a pending handoff alongside the booked complaint, authorize with the second customer's token and use synthetic vehicle `00000000-0000-4000-8000-000000000102`. Submit classification with `safety_flag: true` and `expected_version: 1`, then reauthorize as staff. To switch to that customer, copy the credential with `Set-Clipboard -Value $secondCustomerToken` in the second window and reauthorize in Swagger.

The fixture launcher accepts tokens only from loopback and requires distinct customer and staff tokens. The local advisor UI at `http://127.0.0.1:8765` may send `Authorization: Bearer <staff token>` to the API at `http://127.0.0.1:8000`. Keep the credential in memory. The default deployed app denies both fixture and staff access unless a trusted principal binder is supplied. Follow-up delivery remains a separate worker step.

To inspect persisted results, substitute the complaint UUID and the exact disposable container name printed at startup.

```powershell
$caseId = [guid](Read-Host 'Enter the booked complaint UUID')
$container = Read-Host 'Enter the disposable container name'
if ($container -notmatch '^autocare-local-[0-9a-f]{12}$') { throw 'Enter the exact disposable container name.' }
$sql = "SELECT c.state, a.status AS appointment_status, j.kind, j.status AS job_status FROM autocare.complaint c JOIN autocare.appointment a ON a.complaint_id = c.id JOIN autocare.outbox_job j ON j.appointment_id = a.id WHERE c.id = '$caseId' ORDER BY j.kind;"
docker exec $container psql -X -U postgres -d autocare_local -v ON_ERROR_STOP=1 -c $sql
docker exec $container psql -X -U postgres -d autocare_local -v ON_ERROR_STOP=1 -c 'SELECT complaint_id, status, advisor_ref, acknowledged_at, native_status FROM autocare.handoff;'
```

Expect `AWAITING_CONFIRMATION / COMPLETED / CONFIRM / READY` and `AWAITING_CONFIRMATION / COMPLETED / REMIND / CANCELLED`. The acknowledged handoff shows `ACKNOWLEDGED`, a local advisor reference and timestamp, and `UNVERIFIED` native status.

The staff verification ran the launcher with `-RunTests` (Alembic upgrade and check, then `python -m pytest -q backend`). All six tests passed. Live HTTP and direct PostgreSQL checks confirmed the state and job rows above, completion replay, the pending queue change, and HTTP 403 when a customer token requested a staff action.

## Outbound follow-ups

The backend worker processes one due reminder or post-service confirmation per call to
`backend.worker.followups.run_once(engine, worker, lookup, send)`. The integration supplies a
fresh Contacts lookup and a bounded outbound adapter. Give each external call a timeout below
60 seconds. Return `ACCEPTED` only with a provider reference. Return `RETRY` only when the
provider definitively did not submit the call. A timeout or expired dispatch becomes
`UNKNOWN` and is excluded from automatic retries. A current case with an uncertain or terminal
failed dispatch moves to the advisor queue.

The worker checks current consent, workflow revision, appointment and handoff before dispatch.
Use a direct PostgreSQL connection or a session pooler so the advisory lock survives the
commit before dispatch. Provider delivery reconciliation and live adapter registration are
separate from this worker.

## CRM outbox worker

Use the existing gateway database URL and the Kipps adapter's tenant configuration
from your secret store. The synthetic customer must already have a verified Kipps
contact ID in its PostgreSQL contact link. The adapter factory takes no arguments
and returns an object with `read(contact_ref)` and `write(contact_ref, projection)`
methods. Reads must fail for a missing contact. Writes must patch the mapped contact
without creating one.

```powershell
Set-Location 'C:\Users\BIT\Desktop\autocare-forge'
$env:PYTHONPATH = 'C:\Users\BIT\Desktop\autocare-nexus'
.\.venv\Scripts\python.exe -m backend.worker.crm_sync --adapter integrations.kipps.projection:create_adapter --complaint-id 0f69e622-c36c-437e-a6a6-9d27422f9bf9 --drain
```

Omit `--drain` for continuous polling and omit `--complaint-id` to process all
contacts. The worker takes a per-contact PostgreSQL row lock until
readback completes. Use bounded provider timeouts. Successful readback advances
`contact_link.projected_generation` and marks the job `DELIVERED` together. Read or
write failures retry up to five attempts with backoff. A drain exits when no matching
work is currently due, including when a retry is scheduled for later.

## Controlled voice demo authentication

For each synthetic contact already provisioned in PostgreSQL, generate a fixture with
`python -m backend.provision_demo_pin CUSTOMER_ID CONTACT_UUID`. Enter a disposable random
PIN at the hidden prompt. Combine the hash-only entries into one JSON object outside the
repository and point `AUTOCARE_DEMO_PIN_FIXTURES` at that file. Set
`AUTOCARE_DEMO_INTEGRATION_BEARER` from your secret store to a dedicated random integration
credential. Run one API worker. A restart invalidates sessions and resets attempt counters.

Send the integration bearer to `POST /agent/v1/authenticate` with JSON strings `customer_id`
and `support_pin`. Send the same bearer and returned `session_token` to the demo context and
slots functions. The backend resolves the contact from the session and scopes both reads to
it. Disable access logs and request or response capture on the proxy and any diagnostic
middleware. Retire synthetic fixtures and disposable credentials after the demo.
