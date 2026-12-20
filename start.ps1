param(
    [ValidateRange(1024, 65535)][int]$ApiPort = 8011,
    [ValidateRange(1024, 65535)][int]$WebPort = 5181,
    [switch]$Stop,
    [switch]$PrepareOnly,
    [switch]$TestDependencies
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$frontend = Join-Path $root 'frontend'
$backend = Join-Path $root 'backend'
$runtime = Join-Path $root '.local'
New-Item -ItemType Directory -Path $runtime -Force | Out-Null
$services = Join-Path $runtime "services-$WebPort.json"

function Invoke-Probe([scriptblock]$command) {
    # Windows PowerShell treats redirected native stderr as a terminating error
    # under Stop, even when a negative probe result is expected.
    $ErrorActionPreference = 'SilentlyContinue'
    $output = & $command 2>$null
    return @{ ExitCode = $LASTEXITCODE; Output = $output -join "`n" }
}

function Stop-FintraceProcess($processId, $startTicks) {
    $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
    if ($process -and $process.StartTime.ToUniversalTime().Ticks.ToString() -eq [string]$startTicks) {
        $stopped = Invoke-Probe { & taskkill.exe /PID $process.Id /T /F }
        if ($stopped.ExitCode -ne 0 -and (Get-Process -Id $process.Id -ErrorAction SilentlyContinue)) {
            throw "Could not stop FINTRACE process $($process.Id)."
        }
    }
}

if ($Stop) {
    if (-not (Test-Path -LiteralPath $services)) { Write-Output "No managed FINTRACE session on port $WebPort."; return }
    foreach ($process in (Get-Content -Raw -LiteralPath $services | ConvertFrom-Json)) {
        Stop-FintraceProcess $process.ProcessId $process.StartTicks
    }
    Remove-Item -LiteralPath $services
    Write-Output "Stopped FINTRACE services on web port $WebPort."
    return
}

foreach ($name in @('python', 'node.exe', 'npm.cmd', 'curl.exe')) {
    if (-not (Get-Command $name -ErrorAction SilentlyContinue)) { throw "Missing prerequisite: $name." }
}
if ($ApiPort -eq $WebPort) { throw 'Choose different ports for the API and frontend.' }
if (-not $PrepareOnly) {
    foreach ($port in @($ApiPort, $WebPort)) {
        $probe = [Net.Sockets.TcpClient]::new()
        try { $probe.Connect('127.0.0.1', $port); $inUse = $true }
        catch [Net.Sockets.SocketException] { $inUse = $false }
        finally { $probe.Dispose() }
        if ($inUse) { throw "Port $port is in use. Stop the earlier session or choose another port." }
    }
}
$phase2Env = Join-Path $root '.env'
if (Test-Path -LiteralPath $phase2Env) {
    foreach ($line in Get-Content -LiteralPath $phase2Env) {
        if ($line -match '^(PHASE2_(?:DATABASE_URL|EVIDENCE_KEY|LIMIT_[A-Z_]+))\s*=\s*(.*)$') {
            $settingName = $Matches[1]
            $settingValue = $Matches[2].Trim().Trim('"', "'")
            if ($settingValue -and -not [Environment]::GetEnvironmentVariable($settingName, 'Process')) {
                [Environment]::SetEnvironmentVariable($settingName, $settingValue, 'Process')
            }
        }
    }
}

if (-not $env:PHASE2_DATABASE_URL -and -not ($PrepareOnly -and $env:PHASE2_TEST_DATABASE_URL)) {
    throw 'Set PHASE2_DATABASE_URL in .env or in the current shell.'
}

$bundledDb = Join-Path $runtime 'postgres\pgsql\bin'
$bundledData = Join-Path $runtime 'postgres-data'
if ($env:PHASE2_DATABASE_URL -match '@127\.0\.0\.1:55432/' -and
    (Test-Path -LiteralPath (Join-Path $bundledDb 'pg_isready.exe')) -and
    (Test-Path -LiteralPath (Join-Path $bundledData 'PG_VERSION'))) {
    $ready = Invoke-Probe { & (Join-Path $bundledDb 'pg_isready.exe') -h 127.0.0.1 -p 55432 -t 2 }
    if ($ready.ExitCode -eq 2) {
        $database = Start-Process -FilePath (Join-Path $bundledDb 'postgres.exe') -ArgumentList "-D `"$bundledData`" -h 127.0.0.1 -p 55432" -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runtime 'postgres.out.log') -RedirectStandardError (Join-Path $runtime 'postgres.err.log') -PassThru
        for ($attempt = 0; $attempt -lt 30; $attempt++) {
            if ($database.HasExited) { throw 'PostgreSQL failed to start. Check .local/postgres.err.log.' }
            $ready = Invoke-Probe { & (Join-Path $bundledDb 'pg_isready.exe') -h 127.0.0.1 -p 55432 -t 2 }
            if ($ready.ExitCode -eq 0) { break }
            Start-Sleep -Milliseconds 400
        }
        if ($attempt -eq 30) { throw 'PostgreSQL did not become ready. Check .local/postgres.err.log.' }
    }
}

$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    & python -m venv (Join-Path $root '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the Phase 2 Python environment.' }
}
$imports = Invoke-Probe { & $python -c 'import fastapi, uvicorn, psycopg, cryptography, multipart, PIL, pypdfium2, reportlab, argon2, email_validator' }
if ($imports.ExitCode -ne 0) {
    & $python -m pip install -r (Join-Path $backend 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Could not install Phase 2 Python dependencies.' }
}

if ($TestDependencies) {
    $imports = Invoke-Probe { & $python -c 'import pytest, pytest_cov, httpx, pypdf' }
    if ($imports.ExitCode -ne 0) {
        & $python -m pip install -r (Join-Path $backend 'requirements-dev.txt')
        if ($LASTEXITCODE -ne 0) { throw 'Could not install Phase 2 test dependencies.' }
    }
}

if (-not (Test-Path -LiteralPath (Join-Path $backend 'node_modules\@tesseract.js-data\eng\4.0.0_best_int\eng.traineddata.gz'))) {
    Push-Location $backend
    try {
        & npm.cmd ci
        if ($LASTEXITCODE -ne 0) { throw 'Could not install the Phase 2 OCR engine and local language model.' }
    } finally {
        Pop-Location
    }
}

if (-not (Test-Path -LiteralPath (Join-Path $frontend 'node_modules\vite\bin\vite.js'))) {
    Push-Location $frontend
    try {
        if (Test-Path -LiteralPath 'package-lock.json') { & npm.cmd ci } else { & npm.cmd install }
        if ($LASTEXITCODE -ne 0) { throw 'Could not install Phase 2 frontend dependencies.' }
    } finally {
        Pop-Location
    }
}

if ($PrepareOnly) { return }

$database = Invoke-Probe { & $python -c "import os, psycopg; psycopg.connect(os.environ['PHASE2_DATABASE_URL'].replace('postgresql+psycopg://', 'postgresql://', 1), connect_timeout=5).close()" }
if ($database.ExitCode -ne 0) { throw 'PostgreSQL connection failed. Check PHASE2_DATABASE_URL and confirm PostgreSQL is running.' }
& $python (Join-Path $backend 'evidence_key_setup.py')
if ($LASTEXITCODE -ne 0) { throw 'Could not prepare the evidence key.' }
if (-not $env:PHASE2_EVIDENCE_KEY) {
    $key = Get-Content -LiteralPath $phase2Env | Where-Object { $_ -match '^PHASE2_EVIDENCE_KEY\s*=' } | Select-Object -First 1
    $env:PHASE2_EVIDENCE_KEY = ($key -split '=', 2)[1].Trim().Trim('"', "'")
}

$env:PHASE2_API_PORT = [string]$ApiPort
$apiLog = Join-Path $runtime "api-$ApiPort.err.log"
$webLog = Join-Path $runtime "web-$WebPort.err.log"
$api = Start-Process -FilePath $python -ArgumentList "-m uvicorn main:app --host 127.0.0.1 --port $ApiPort --no-proxy-headers --no-access-log" -WorkingDirectory $backend -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runtime "api-$ApiPort.out.log") -RedirectStandardError $apiLog -PassThru
$web = $null
try {
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        if ($api.HasExited) { throw "API failed to start. Check $apiLog." }
        $health = Invoke-Probe { & curl.exe --noproxy '*' -fsS --max-time 1 "http://127.0.0.1:$ApiPort/api/health" }
        if ($health.ExitCode -eq 0 -and $health.Output -match '"status":"ok"') { break }
        Start-Sleep -Milliseconds 350
    }
    if ($attempt -eq 30) { throw "API did not become ready. Check $apiLog." }
    $node = (Get-Command node.exe).Source
    $web = Start-Process -FilePath $node -ArgumentList "node_modules/vite/bin/vite.js --port $WebPort" -WorkingDirectory $frontend -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runtime "web-$WebPort.out.log") -RedirectStandardError $webLog -PassThru
    for ($attempt = 0; $attempt -lt 12; $attempt++) {
        if ($web.HasExited) { throw "Vite failed to start. Check $webLog." }
        $page = Invoke-Probe { & curl.exe --noproxy '*' -fsS --max-time 1 "http://127.0.0.1:$WebPort/" }
        if ($page.ExitCode -eq 0 -and $page.Output -match 'FINTRACE') { break }
        Start-Sleep -Milliseconds 350
    }
    if ($attempt -eq 12) { throw "The frontend did not become ready. Check $webLog." }
    @($web, $api) | ForEach-Object {
        @{ProcessId = $_.Id; StartTicks = $_.StartTime.ToUniversalTime().Ticks.ToString()}
    } | ConvertTo-Json | Set-Content -LiteralPath $services -Encoding utf8
} catch {
    foreach ($process in @($web, $api)) {
        if ($process -and -not $process.HasExited) { Stop-FintraceProcess $process.Id $process.StartTime.ToUniversalTime().Ticks.ToString() }
    }
    throw
}

Write-Output "FINTRACE Phase 2: http://127.0.0.1:$WebPort/ (API: http://127.0.0.1:$ApiPort/api/health)"
Write-Output "Stop with .\start.ps1 -Stop -WebPort $WebPort"
