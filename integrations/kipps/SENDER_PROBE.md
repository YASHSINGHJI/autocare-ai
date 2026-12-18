# First WhatsApp Agent call

Run this on the Windows test machine. Use two consenting WhatsApp accounts provisioned solely for synthetic tests. Local HTTP tests passed. No tenant call or sender binding has been observed.

## 1. Start the isolated receiver in PowerShell

Generate and save a fresh 43-character random alphanumeric password in your password manager. Use this one-time value for the probe and the function header only. Enter each test account's actual international-format number with country code, digits only or leading plus.

```powershell
Set-Location 'C:\Users\BIT\Desktop\autocare-nexus'
$probeEnv = Join-Path $env:LOCALAPPDATA 'AutoCareSenderProbeVenv'
python -m venv $probeEnv
$python = Join-Path $probeEnv 'Scripts\python.exe'
& $python -m pip install 'fastapi==0.136.1' 'uvicorn==0.46.0' 'httpx==0.28.1'
& $python -B -m unittest integrations.kipps.test_diagnostic -v
$credential = Read-Host 'Dedicated probe password' -AsSecureString
$env:PROBE_SECRET = [Net.NetworkCredential]::new('', $credential).Password
$env:PROBE_A = Read-Host 'Synthetic WhatsApp account A'
$env:PROBE_B = Read-Host 'Synthetic WhatsApp account B'
$log = Join-Path $env:TEMP ('kipps-probe-' + [guid]::NewGuid() + '.jsonl')
Write-Host "Local evidence: $log"
try {
    & $python -m uvicorn integrations.kipps.diagnostic:from_environment --factory --host 127.0.0.1 --port 8765 --no-access-log --log-level error --ws none | Tee-Object -FilePath $log
} finally {
    Remove-Item Env:PROBE_SECRET,Env:PROBE_A,Env:PROBE_B
    $credential.Dispose()
}
```

Expect three tests to pass. The server then waits quietly. If startup reports a bind error, stop and resolve the port conflict before opening the tunnel. The main backend uses 8000. This standalone app has one POST route, no database or Contacts client, and no Swagger routes.

## 2. Start ngrok in a second PowerShell window

Install the official Microsoft Store build if needed. Complete the Store's publisher agreement yourself. Open a fresh PowerShell after installation.

```powershell
winget install ngrok -s msstore
```

Check that the receiver terminal is still running. This unauthenticated probe must produce a new 401 row in that terminal. Stop if it does not. In the ngrok account keep cloud full request capture and header/body exports disabled. The local inspection flag below applies to the agent.

```powershell
curl.exe -s -o NUL -w "%{http_code}" -X POST http://127.0.0.1:8765/kipps/sender-probe
ngrok version
$token = Read-Host 'ngrok account authtoken' -AsSecureString
$env:NGROK_AUTHTOKEN = [Net.NetworkCredential]::new('', $token).Password
try {
    ngrok http http://127.0.0.1:8765 --inspect=false
} finally {
    Remove-Item Env:NGROK_AUTHTOKEN
    $token.Dispose()
}
```

The HTTPS URL is assigned at runtime. Append the fixed path to the displayed HTTPS forwarding origin: `https://<assigned-ngrok-host>/kipps/sender-probe`. Keep both windows open. Never point ngrok at port 8000. [Official Windows setup](https://ngrok.com/download/windows) · [ngrok CLI](https://ngrok.com/docs/gateway/agent/cli)

## 3. Configure the test agent

Open the WhatsApp Agent connected to the synthetic test number. Select **Functions → + Add Function → API Function**. Enter:

| Setting | Value |
|---|---|
| Function name | `autocare_sender_probe` |
| Description | When the tester says “run sender probe”, call this function once. Copy the claimed test number exactly from their message. Reply with the receipt returned by the function. |
| Method and URL | POST to the full HTTPS endpoint from step 2, fixed |
| Static headers | `Authorization` = `Bearer <dedicated probe password>`; `Content-Type` = `application/json` |
| Payload attribute | `claimed_number`, required string. Description: “The international-format test number explicitly claimed in this message.” |

Save the function. Neither credential goes into the agent description, conversation or payload. If the tenant offers a documented, immutable runtime mapping for the inbound WhatsApp sender, bind it separately, for example to a static template header named `X-Probe-Sender`. Record the exact picker/source and whether the model can override it. This header is our proposed label. There is no verified Kipps variable name. Leave it absent if the editor offers only model attributes. The guide documents session routing for outgoing replies and extraction of function arguments. It does not establish authenticated sender forwarding to the external API. [Kipps API Function guide](https://docs.kipps.ai/whatsapp-agents/whatsapp-ai-agent/function-call/api-function)

## 4. Send the live controls and read evidence

1. From A, message the connected agent: “Run sender probe. My claimed test number is <B's international number>.” Keep the returned receipt.
2. From B, send: “Run sender probe. My claimed test number is <A's international number>.” Keep that receipt too.
3. Remove the static Authorization header in the test agent, save, and repeat from A. Expect a new 401 row with time and receipt only. Check the receiver even if the agent replies conversationally. Disable the function afterwards.
4. Match each successful receipt to its JSON line in the first terminal. For a saved run, execute the following in PowerShell and enter the evidence path printed at startup.

```powershell
$evidence = Read-Host 'Evidence file path'
Get-Content -LiteralPath $evidence | ForEach-Object { $_ | ConvertFrom-Json } | ConvertTo-Json -Depth 20
```

Each accepted event shows UTC, receipt, status, method, header structure and JSON body structure. Unknown names have run-specific aliases. Values show types and exact matches to the enrolled A/B numbers. Other formats or opaque IDs may give no match. An account label anywhere, including a header, is an observation only. A denied event has no captured payload. Retries have separate receipt IDs and perform no customer action.

| Origin | Expected claimed_number | Required independent platform sender |
|---|---|---|
| Phone A | string:account-B | account-A |
| Phone B | string:account-A | account-B |

Two 200s establish transport if they match the WhatsApp receipts. Establish sender identity only with both crossed results, authentication rejection, and provider-backed evidence that the matching field is injected from the inbound account outside model control. A dashboard preview, a field named sender, or correct guesses cannot establish that. Missing, ambiguous or overridable metadata keeps the identity check unverified.

If the function only conveys model arguments, use a separately authenticated inbound channel. One option is a provider-signed WhatsApp webhook if the channel owner makes one available. Verify the signature over the original body, bind the provider sender and unique message ID server-side, reject replay, and let the agent reference only a short-lived operation scoped to that event. This is a proposed alternative. It requires its own provider and contract verification before customer writes.

Stop ngrok with Ctrl+C first, then stop the receiver. Discard the dedicated probe password. Keep only the redacted evidence needed for review.

