param(
    [ValidateRange(1024, 65535)] [int] $Port = 8000,
    [switch] $CopyToken,
    [switch] $CopyStaffToken,
    [switch] $RunTests,
    [switch] $AgentGateway
)

$ErrorActionPreference = 'Stop'
if ($CopyStaffToken -and ($CopyToken -or $AgentGateway)) {
    throw 'Staff credentials are available only on the local staff app.'
}
$repo = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repo '.venv/Scripts/python.exe'
if (!(Test-Path -LiteralPath $python)) {
    throw 'Create .venv and install backend/requirements.txt first.'
}

function Assert-Exit([string] $operation) {
    if ($LASTEXITCODE -ne 0) {
        throw "$operation failed with exit code $LASTEXITCODE"
    }
}

$container = 'autocare-local-' + [Guid]::NewGuid().ToString('N').Substring(0, 12)
$adminPassword = [Guid]::NewGuid().ToString('N')
$runtimePassword = [Guid]::NewGuid().ToString('N')
$previous = @{}
$generatedFixture = $null
$postgresStarted = $false
foreach ($variable in @('POSTGRES_PASSWORD', 'DATABASE_URL', 'AUTOCARE_LOCAL_TOKEN',
        'AUTOCARE_LOCAL_STAFF_TOKEN', 'AUTOCARE_RUN_POSTGRES_TESTS',
        'AUTOCARE_DEMO_INTEGRATION_BEARER', 'AUTOCARE_DEMO_PIN_FIXTURES')) {
    $previous[$variable] = [Environment]::GetEnvironmentVariable($variable, 'Process')
}

Push-Location $repo
try {
    $env:POSTGRES_PASSWORD = $adminPassword
    $postgresArgs = @('run', '--detach', '--rm', '--name', $container, '--publish', '127.0.0.1::5432',
        '--env', 'POSTGRES_PASSWORD', '--env', 'POSTGRES_DB=autocare_local', 'postgres:16-alpine')
    docker @postgresArgs | Out-Null
    Assert-Exit 'Starting PostgreSQL'
    $postgresStarted = $true
    Write-Host "Disposable PostgreSQL container: $container"
    $pgPort = (docker port $container 5432).Split(':')[-1]
    Assert-Exit 'Reading the PostgreSQL port'

    $ready = $false
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        docker exec $container pg_isready -h 127.0.0.1 -U postgres -d autocare_local | Out-Null
        if ($LASTEXITCODE -eq 0) {
            $ready = $true
            break
        }
        Start-Sleep -Seconds 1
    }
    if (!$ready) {
        throw 'PostgreSQL did not become ready.'
    }

    $env:DATABASE_URL = "postgresql+psycopg://postgres:${adminPassword}@127.0.0.1:${pgPort}/autocare_local"
    & $python -m alembic -c migrations/alembic.ini upgrade head
    Assert-Exit 'Applying migrations'
    & $python -m alembic -c migrations/alembic.ini check
    Assert-Exit 'Checking migrations'
    if ($RunTests) {
        $env:AUTOCARE_RUN_POSTGRES_TESTS = '1'
        $env:AUTOCARE_DEMO_INTEGRATION_BEARER = $null
        $env:AUTOCARE_DEMO_PIN_FIXTURES = $null
        try {
            & $python -m pytest -q backend
            Assert-Exit 'Running backend tests'
        }
        finally {
            $env:AUTOCARE_DEMO_INTEGRATION_BEARER = $previous['AUTOCARE_DEMO_INTEGRATION_BEARER']
            $env:AUTOCARE_DEMO_PIN_FIXTURES = $previous['AUTOCARE_DEMO_PIN_FIXTURES']
        }
        # This container is new for each launch. Clear test rows before seeding the demo.
        $resetTestRows = 'SET client_min_messages TO warning; TRUNCATE autocare.contact_link, autocare.slot, autocare.command_receipt CASCADE;'
        docker exec $container psql -q -X -U postgres -d autocare_local -v ON_ERROR_STOP=1 -c $resetTestRows
        Assert-Exit 'Clearing disposable test data'
    }
    & $python -m backend.persistence.fixtures
    Assert-Exit 'Loading synthetic fixtures'

    @"
CREATE ROLE autocare_app LOGIN PASSWORD '$runtimePassword';
GRANT USAGE ON SCHEMA autocare TO autocare_app;
GRANT SELECT, UPDATE ON autocare.contact_link TO autocare_app;
GRANT SELECT ON autocare.vehicle TO autocare_app;
GRANT SELECT, UPDATE ON autocare.slot TO autocare_app;
GRANT SELECT, INSERT, UPDATE ON autocare.complaint TO autocare_app;
GRANT SELECT, INSERT ON autocare.command_receipt, autocare.case_event TO autocare_app;
GRANT SELECT, INSERT, UPDATE ON autocare.action_proposal TO autocare_app;
GRANT SELECT, INSERT ON autocare.appointment, autocare.handoff TO autocare_app;
GRANT UPDATE (status, completed_at) ON autocare.appointment TO autocare_app;
GRANT UPDATE (status, advisor_ref, acknowledged_at, disposition, native_status, external_ref, reconciled_at)
ON autocare.handoff TO autocare_app;
GRANT SELECT, INSERT, UPDATE ON autocare.outbox_job TO autocare_app;
"@ | docker exec -i $container psql -U postgres -d autocare_local -v ON_ERROR_STOP=1 | Out-Null
    Assert-Exit 'Provisioning the local application role'

    $env:DATABASE_URL = "postgresql+psycopg://autocare_app:${runtimePassword}@127.0.0.1:${pgPort}/autocare_local"
    if ($AgentGateway) {
        if (!$env:AUTOCARE_DEMO_INTEGRATION_BEARER) {
            $env:AUTOCARE_DEMO_INTEGRATION_BEARER = [Guid]::NewGuid().ToString('N') + [Guid]::NewGuid().ToString('N')
        }
        if (!$env:AUTOCARE_DEMO_PIN_FIXTURES) {
            $generatedFixture = New-TemporaryFile
            $fixtureJson = & $python -m backend.provision_demo_pin 'demo-customer' '00000000-0000-4000-8000-000000000001'
            Assert-Exit 'Provisioning the synthetic support PIN'
            [IO.File]::WriteAllLines($generatedFixture.FullName, [string[]] $fixtureJson)
            $env:AUTOCARE_DEMO_PIN_FIXTURES = $generatedFixture.FullName
        }
        if ($CopyToken) {
            Set-Clipboard -Value $env:AUTOCARE_DEMO_INTEGRATION_BEARER
        }
        Write-Host "Agent gateway: http://127.0.0.1:${Port}/agent/v1/"
        $serverArgs = @('-m', 'uvicorn', 'backend.agent_gateway:create_gateway', '--factory',
            '--host', '127.0.0.1', '--port', $Port, '--workers', '1', '--no-proxy-headers', '--no-access-log')
        & $python @serverArgs
        Assert-Exit 'Running the agent gateway'
        return
    }
    if (!$env:AUTOCARE_LOCAL_TOKEN) {
        $env:AUTOCARE_LOCAL_TOKEN = [Guid]::NewGuid().ToString('N') + [Guid]::NewGuid().ToString('N')
    }
    if (!$env:AUTOCARE_LOCAL_STAFF_TOKEN) {
        $env:AUTOCARE_LOCAL_STAFF_TOKEN = [Guid]::NewGuid().ToString('N') + [Guid]::NewGuid().ToString('N')
    }
    if ($CopyStaffToken) {
        Set-Clipboard -Value $env:AUTOCARE_LOCAL_STAFF_TOKEN
    }
    if ($CopyToken) {
        Set-Clipboard -Value $env:AUTOCARE_LOCAL_TOKEN
    }
    Write-Host "Swagger UI: http://127.0.0.1:${Port}/docs"
    Write-Host "Database health: http://127.0.0.1:${Port}/health"
    $serverArgs = @('-m', 'uvicorn', 'backend.local:create_local_app', '--factory', '--host', '127.0.0.1',
        '--port', $Port, '--no-proxy-headers', '--no-access-log')
    & $python @serverArgs
    Assert-Exit 'Running FastAPI'
}
finally {
    if ($generatedFixture) {
        Remove-Item -LiteralPath $generatedFixture.FullName -Force
    }
    if ($AgentGateway -and $postgresStarted) {
        docker stop $container | Out-Null
    }
    foreach ($variable in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($variable, $previous[$variable], 'Process')
    }
    Pop-Location
}
