# Smoke test for Windows PowerShell: build and start EarlyRx (no .env, no keys), check it, then stop it.
#   powershell -ExecutionPolicy Bypass -File scripts\smoke.ps1   ($env:KEEP_UP=1 leaves it running)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$port = if ($env:EARLYRX_PORT) { $env:EARLYRX_PORT } else { "8080" }
$base = "http://localhost:$port"
if (Test-Path .env) { Write-Host "Note: a .env file exists and will be used." }
try {
    Write-Host "1/5 Building and starting..."
    if ($env:SKIP_BUILD -eq "1") { docker compose up -d } else { docker compose up -d --build }
    if ($LASTEXITCODE -ne 0) { throw "docker compose up failed" }

    Write-Host "2/5 Waiting for /api/health..."
    $ok = $false
    for ($i = 0; $i -lt 60; $i++) {
        try { $h = Invoke-RestMethod "$base/api/health" -TimeoutSec 3; $ok = $true; break } catch { Start-Sleep 2 }
    }
    if (-not $ok) { throw "health check did not pass within 120 s" }
    $h | ConvertTo-Json -Compress

    Write-Host "3/5 Main screen..."
    $page = (Invoke-WebRequest "$base/" -UseBasicParsing).Content
    if ($page -notmatch "<title>[^<]*EarlyRx") { throw "/ did not return the EarlyRx page" }
    Write-Host "OK: / serves the EarlyRx app"

    Write-Host "4/5 Reader and voice in use..."
    $s = Invoke-RestMethod "$base/api/health"
    if (-not $s.speech) { throw "/api/health does not say which voice speaks" }
    Write-Host ("OK: offline reader = {0}, speech = {1}" -f $s.offline, $s.speech)

    Write-Host "5/5 One spoken-style order, read offline..."
    $chemists = Invoke-RestMethod "$base/api/chemists"
    $cid = $chemists[0].chemist_id
    $body = @{ chemist_id = $cid; text = "Dolo 650 das patta, ORS bees packet, Azithral 500 paanch strip" } | ConvertTo-Json
    $p = Invoke-RestMethod "$base/api/voice/preview" -Method Post -Body $body -ContentType "application/json"
    if (-not $p.lines) { throw "order parse returned no lines" }
    Write-Host ("OK: {0} lines read" -f @($p.lines).Count)

    $logs = docker compose logs earlyrx 2>&1 | Out-String
    if ($logs -match '"level": "(ERROR|CRITICAL)"|Traceback') { throw "errors in logs" }
    Write-Host "SMOKE TEST PASSED"
} catch {
    Write-Host "FAIL: $_"
    docker compose logs --tail 60 earlyrx
    exit 1
} finally {
    if ($env:KEEP_UP -ne "1") { docker compose down | Out-Null }
}
