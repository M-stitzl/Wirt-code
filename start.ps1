# Startet Backend (Port 8000) und Frontend (Port 3000) und öffnet den Browser.
# Aufruf per Doppelklick auf start.bat. Mit BOM speichern, sonst liest PowerShell 5.1 Umlaute falsch.
param([switch]$NoBrowser)

$ErrorActionPreference = 'Stop'
$api = Join-Path $PSScriptRoot 'apps\api'
$web = Join-Path $PSScriptRoot 'apps\web'
$envFile = Join-Path $PSScriptRoot '.env'
$started = @()

function Write-Step([string]$text) { Write-Host "`n> $text" -ForegroundColor Cyan }

function Get-EnvValue([string]$name) {
    $line = Get-Content $envFile -Encoding UTF8 | Where-Object { $_ -match "^\s*$name\s*=" } | Select-Object -Last 1
    if ($line) { ($line -split '=', 2)[1].Trim().Trim('"', "'") }
}

function Test-Port([int]$port) {
    $client = New-Object Net.Sockets.TcpClient
    try { $client.Connect('127.0.0.1', $port); $true } catch { $false } finally { $client.Close() }
}

function Wait-Server([Diagnostics.Process]$process, [int]$port, [string]$name) {
    $deadline = (Get-Date).AddSeconds(90)
    while (-not (Test-Port $port)) {
        if ($process.HasExited) { throw "$name ist beim Start abgebrochen. Die Ursache steht weiter oben." }
        if ((Get-Date) -gt $deadline) { throw "$name antwortet nach 90 Sekunden noch nicht." }
        Start-Sleep -Milliseconds 300
    }
}

try {
    Write-Step 'Voraussetzungen prüfen'
    # Frisch installierte Programme stehen erst nach einer Neuanmeldung im geerbten PATH.
    $env:Path = @($env:Path, [Environment]::GetEnvironmentVariable('Path', 'Machine'),
        [Environment]::GetEnvironmentVariable('Path', 'User')) -join ';'
    $missing = @()
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { $missing += 'winget install --id astral-sh.uv -e' }
    if (-not (Get-Command node -ErrorAction SilentlyContinue)) { $missing += 'winget install --id OpenJS.NodeJS.LTS -e' }
    if ($missing) {
        throw "Es fehlen Programme. Einmalig in PowerShell ausführen, danach erneut starten:`n  $($missing -join "`n  ")"
    }
    if ([version](node --version).TrimStart('v') -lt [version]'20.9') {
        throw "Node ist zu alt, nötig ist mindestens 20.9:`n  winget upgrade --id OpenJS.NodeJS.LTS -e"
    }

    if (-not (Test-Path $envFile)) {
        Copy-Item (Join-Path $PSScriptRoot '.env.example') $envFile
        Start-Process notepad.exe "`"$envFile`""
        throw 'Die Datei .env wurde angelegt und geöffnet. Bitte FINNHUB_API_KEY und SEC_USER_AGENT eintragen, speichern und erneut starten.'
    }
    if (-not (Get-EnvValue 'SEC_USER_AGENT')) { throw 'In .env fehlt SEC_USER_AGENT, Format: "Name email@example.com".' }
    if (-not (Get-EnvValue 'FINNHUB_API_KEY')) {
        Write-Warning 'In .env fehlt FINNHUB_API_KEY: Suche, News und Live-Kurse für Aktien funktionieren nicht.'
    }

    foreach ($port in 8000, 3000) {
        if (Test-Port $port) { throw "Port $port ist schon belegt. Läuft das Terminal bereits in einem anderen Fenster?" }
    }

    Write-Step 'Backend vorbereiten'
    Push-Location $api
    uv sync --locked
    if ($LASTEXITCODE) { throw 'uv sync ist fehlgeschlagen.' }
    Pop-Location

    $lock = Join-Path $web 'package-lock.json'
    $installed = Join-Path $web 'node_modules\.package-lock.json'
    if (-not (Test-Path $installed) -or (Get-Item $lock).LastWriteTime -gt (Get-Item $installed).LastWriteTime) {
        Write-Step 'Frontend vorbereiten (beim ersten Mal dauert das etwas)'
        Push-Location $web
        npm.cmd ci --no-fund
        if ($LASTEXITCODE) { throw 'npm ci ist fehlgeschlagen.' }
        Pop-Location
    }

    Write-Step 'Backend und Frontend starten'
    # Nur 127.0.0.1: Andere Geräte im Netzwerk sollen die Kurse nicht abrufen können.
    $backend = Start-Process (Join-Path $api '.venv\Scripts\python.exe') -WorkingDirectory $api -NoNewWindow -PassThru `
        -ArgumentList '-m uvicorn main:app --host 127.0.0.1 --port 8000'
    $started += $backend
    Wait-Server $backend 8000 'Das Backend'
    $frontend = Start-Process (Get-Command node).Source -WorkingDirectory $web -NoNewWindow -PassThru `
        -ArgumentList 'node_modules/next/dist/bin/next dev --hostname 127.0.0.1 --port 3000'
    $started += $frontend
    Wait-Server $frontend 3000 'Das Frontend'

    if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:3000' }
    Write-Host "`nDas Terminal läuft: http://127.0.0.1:3000" -ForegroundColor Green
    Write-Host "Zum Beenden Strg+C drücken oder dieses Fenster schließen.`n"

    while (-not ($backend.HasExited -or $frontend.HasExited)) { Start-Sleep -Seconds 1 }
    throw 'Backend oder Frontend wurde beendet. Die Ursache steht weiter oben.'
}
catch {
    Write-Host "`n$($_.Exception.Message)" -ForegroundColor Red
    $failed = $true
}
finally {
    # Nur die selbst gestarteten Prozesse samt Kindprozessen beenden.
    foreach ($process in $started) {
        if (-not $process.HasExited) { taskkill.exe /PID $process.Id /T /F | Out-Null }
    }
}
if ($failed) {
    if (-not $NoBrowser) { Read-Host "`nEnter schließt das Fenster" | Out-Null }
    exit 1
}
