param(
    [ValidateRange(1024, 65535)] [int] $Port = 8000,
    [switch] $CopyToken,
    [switch] $CopyStaffToken,
    [switch] $RunTests
)

$ErrorActionPreference = 'Stop'
if ($CopyToken -and $CopyStaffToken) {
    throw 'Choose one credential to copy.'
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
foreach ($variable in @('POSTGRES_PASSWORD', 'DATABASE_URL', 'AUTOCARE_LOCAL_TOKEN',
        'AUTOCARE_LOCAL_STAFF_TOKEN', 'AUTOCARE_RUN_POSTGRES_TESTS')) {
    $previous[$variable] = [Environment]::GetEnvironmentVariable($variable, 'Process')
}

Push-Location $repo
try {
    $env:POSTGRES_PASSWORD = $adminPassword
    $postgresArgs = @('run', '--detach', '--rm', '--name', $container, '--publish', '127.0.0.1::5432',
        '--env', 'POSTGRES_PASSWORD', '--env', 'POSTGRES_DB=autocare_local', 'postgres:16-alpine')
    docker @postgresArgs | Out-Null
    Assert-Exit 'Starting PostgreSQL'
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
        & $python -m pytest -q backend
        Assert-Exit 'Running backend tests'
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
GRANT SELECT, INSERT ON autocare.appointment, autocare.handoff TO autocare_app;
GRANT UPDATE (status, completed_at) ON autocare.appointment TO autocare_app;
GRANT UPDATE (status, advisor_ref, acknowledged_at, disposition, native_status, external_ref, reconciled_at)
ON autocare.handoff TO autocare_app;
GRANT SELECT, INSERT, UPDATE ON autocare.outbox_job TO autocare_app;
"@ | docker exec -i $container psql -U postgres -d autocare_local -v ON_ERROR_STOP=1 | Out-Null
    Assert-Exit 'Provisioning the local application role'

    $env:DATABASE_URL = "postgresql+psycopg://autocare_app:${runtimePassword}@127.0.0.1:${pgPort}/autocare_local"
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
    foreach ($variable in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($variable, $previous[$variable], 'Process')
    }
    Pop-Location
}
