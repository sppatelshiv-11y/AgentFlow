# Launch the extracted local AgentFlow project without replacing existing secrets.
$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    if (!(Test-Path "docker-compose.yml") -or !(Test-Path ".env.example")) {
        throw "This must be run from the extracted AgentFlow folder containing docker-compose.yml and .env.example."
    }
    if (!(Get-Command docker -ErrorAction SilentlyContinue)) {
        throw "Docker CLI not found. Install and start Docker Desktop, then reopen PowerShell."
    }
    docker compose version
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose v2 is unavailable." }
    docker info --format '{{.ServerVersion}}'
    if ($LASTEXITCODE -ne 0) { throw "Docker Desktop is not running or the daemon is unavailable." }
    if (!(Test-Path ".env")) {
        Copy-Item ".env.example" ".env"
        Write-Host "Created .env from the local-development template."
    }
    docker compose config --quiet
    if ($LASTEXITCODE -ne 0) { throw "Compose configuration failed. Review .env." }
    docker compose up -d --build
    if ($LASTEXITCODE -ne 0) { throw "Container startup failed. Run docker compose logs to investigate." }
    docker compose ps
    if ($LASTEXITCODE -ne 0) { throw "Could not inspect running services." }

    $frontendPort = "5173"
    $apiPort = "8000"
    foreach ($line in Get-Content ".env") {
        if ($line -match '^\s*FRONTEND_PORT\s*=\s*(\d+)\s*$') { $frontendPort = $Matches[1] }
        if ($line -match '^\s*API_PORT\s*=\s*(\d+)\s*$') { $apiPort = $Matches[1] }
    }
    if ($env:FRONTEND_PORT) { $frontendPort = $env:FRONTEND_PORT }
    if ($env:API_PORT) { $apiPort = $env:API_PORT }
    Write-Host "Dashboard: http://localhost:$frontendPort"
    Write-Host "API docs:  http://localhost:$apiPort/docs"
    Write-Host "Wait for services to become healthy. Test with: python tests/part4_recovery.py --base http://127.0.0.1:$apiPort"
} finally {
    Pop-Location
}
