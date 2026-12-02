# Shared portable lifecycle helpers for start.ps1, stop.ps1, restart.ps1, and status.ps1.
# Expects $RepoRoot to be defined by the calling root script ($PSScriptRoot).

Set-StrictMode -Version Latest

function Get-IdpRuntimePaths {
    param([string]$Root)
    $runtimeDir = Join-Path $Root ".runtime"
    $logsDir = Join-Path $runtimeDir "logs"
    return @{
        RepoRoot      = $Root
        BackendDir    = (Join-Path $Root "backend")
        FrontendDir   = (Join-Path $Root "frontend")
        VenvPython    = (Join-Path $Root "backend\.venv\Scripts\python.exe")
        ViteEntry     = (Join-Path $Root "frontend\node_modules\vite\bin\vite.js")
        DefaultEnv    = (Join-Path $Root ".env")
        OllamaEnv     = (Join-Path $Root ".env.ollama")
        DockerEnv     = (Join-Path $Root ".env.docker")
        ComposeFile   = (Join-Path $Root "docker-compose.yml")
        RuntimeDir    = $runtimeDir
        LogsDir       = $logsDir
        StateFile     = (Join-Path $runtimeDir "native_state.json")
    }
}

function Read-IdpEnvFile {
    param([string]$Path)
    $vars = @{}
    if (-not (Test-Path $Path)) { return $vars }
    foreach ($line in Get-Content -Path $Path -Encoding UTF8) {
        if ($line -match '^\s*#' -or $line -match '^\s*$') { continue }
        if ($line -match '^\s*([^=]+?)\s*=\s*(.*)$') {
            $key = $Matches[1].Trim()
            $val = $Matches[2].Trim()
            if (($val.StartsWith('"') -and $val.EndsWith('"')) -or ($val.StartsWith("'") -and $val.EndsWith("'"))) {
                if ($val.Length -ge 2) { $val = $val.Substring(1, $val.Length - 2) }
            }
            $vars[$key] = $val
        }
    }
    return $vars
}

function Rotate-IdpLogIfLarge {
    param([string]$LogPath, [long]$MaxBytes = 5242880)
    if (Test-Path $LogPath) {
        $item = Get-Item $LogPath -ErrorAction SilentlyContinue
        if ($item -and $item.Length -gt $MaxBytes) {
            $backup = "$LogPath.prev"
            Move-Item -Path $LogPath -Destination $backup -Force
        }
    }
}

function Test-IdpTcpPort {
    param([string]$TargetHost = "127.0.0.1", [int]$Port, [int]$TimeoutMs = 1500)
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $iar = $client.BeginConnect($TargetHost, $Port, $null, $null)
        if (-not $iar.AsyncWaitHandle.WaitOne($TimeoutMs, $false)) { return $false }
        $client.EndConnect($iar)
        return $true
    } catch {
        return $false
    } finally {
        $client.Dispose()
    }
}

function Get-ListeningPortOwners {
    param([int]$Port)
    $owners = @()
    $conns = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if ($conns) {
        foreach ($procId in ($conns | Select-Object -ExpandProperty OwningProcess -Unique)) {
            $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $procId" -ErrorAction SilentlyContinue
            $owners += [pscustomobject]@{
                Pid         = [int]$procId
                Name        = if ($proc) { $proc.Name } else { "unknown" }
                CommandLine = if ($proc) { $proc.CommandLine } else { "" }
            }
        }
    }
    return $owners
}

function Get-IdpNativeState {
    param([string]$StateFile)
    if (-not (Test-Path $StateFile)) { return $null }
    try {
        return (Get-Content -Path $StateFile -Raw -Encoding UTF8 | ConvertFrom-Json)
    } catch {
        return $null
    }
}

function Test-IdpTrackedProcessAlive {
    param([pscustomobject]$Entry, [string]$ExpectedToken, [string]$RepoRoot)
    if (-not $Entry -or -not $Entry.Pid) { return $false }
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $([int]$Entry.Pid)" -ErrorAction SilentlyContinue
    if (-not $proc) { return $false }
    $cmd = [string]$proc.CommandLine
    if (-not $cmd) { return $false }
    if ($cmd -notmatch [regex]::Escape($ExpectedToken)) { return $false }
    if ($Entry.RepoRoot -and ($cmd -notmatch [regex]::Escape($Entry.RepoRoot))) {
        # Backend uvicorn/worker uses WorkingDirectory; verify via CommandLine or recorded Executable match
        if ($proc.Name -notmatch '^(python|node)') { return $false }
    }
    return $true
}

function Wait-IdpHttpReady {
    param(
        [string]$Url,
        [int]$TimeoutSeconds = 45,
        [scriptblock]$BodyValidator = $null
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
            if ($resp.StatusCode -eq 200) {
                if ($null -eq $BodyValidator) { return $true }
                if (& $BodyValidator $resp.Content) { return $true }
            }
        } catch {
            # Service still starting
        }
        Start-Sleep -Milliseconds 500
    }
    return $false
}

function Resolve-IdpDockerExecutable {
    $cmd = Get-Command docker -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidates = @()
    if ($env:LOCALAPPDATA) { $candidates += (Join-Path $env:LOCALAPPDATA "Programs\DockerDesktop\resources\bin\docker.exe") }
    if ($env:ProgramFiles) { $candidates += (Join-Path $env:ProgramFiles "Docker\Docker\resources\bin\docker.exe") }
    foreach ($scope in @("User", "Machine")) {
        $p = [Environment]::GetEnvironmentVariable("Path", $scope)
        if ($p) {
            foreach ($dir in ($p -split ";")) {
                if ($dir -and ($dir -match "Docker")) {
                    $candidates += (Join-Path $dir "docker.exe")
                }
            }
        }
    }
    foreach ($c in ($candidates | Select-Object -Unique)) {
        if ($c -and (Test-Path $c)) {
            $binDir = Split-Path -Parent $c
            if ($env:PATH -notmatch [regex]::Escape($binDir)) {
                $env:PATH = "$binDir;$env:PATH"
            }
            return $c
        }
    }
    return $null
}

function Assert-DockerAvailable {
    $dockerExe = Resolve-IdpDockerExecutable
    if (-not $dockerExe) {
        throw @"
Docker CLI ('docker') is not installed or not on PATH.
Install prerequisites on Windows:
  1. Install WSL2: wsl --install (restart required if WSL2 is not installed)
  2. Install Docker Desktop for Windows with WSL2 backend enabled
  3. Re-open terminal and run: docker compose version
See DEPLOYMENT.md for complete installation instructions.
"@
    }
    & $dockerExe info *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "Docker CLI is installed, but the Docker daemon is not running. Start Docker Desktop / Docker Engine and retry."
    }
    return $dockerExe
}

function Start-IdpNative {
    param(
        [string]$Root,
        [bool]$EnableAI = $false,
        [bool]$OpenBrowser = $true,
        [string]$CustomEnvFile = ""
    )

    $paths = Get-IdpRuntimePaths -Root $Root
    if (-not (Test-Path $paths.VenvPython)) {
        throw "Python virtual environment not found at '$($paths.VenvPython)'. Run: cd backend; python -m venv .venv; .\.venv\Scripts\pip.exe install -r requirements.txt"
    }
    $nodeCmd = Get-Command node -ErrorAction SilentlyContinue
    if (-not $nodeCmd) {
        throw "Node.js ('node') was not found on PATH. Install Node.js 20+ before running native mode."
    }
    if (-not (Test-Path $paths.ViteEntry)) {
        throw "Frontend dependencies are missing ('$($paths.ViteEntry)' not found). Run: cd frontend; npm install"
    }

    # Check Tesseract prerequisite
    $tessCmd = Get-Command tesseract -ErrorAction SilentlyContinue
    $defaultTess = "C:\Program Files\Tesseract-OCR\tesseract.exe"
    if (-not $tessCmd -and -not (Test-Path $defaultTess)) {
        Write-Warning "Tesseract OCR was not detected on PATH or '$defaultTess'. OCR on scanned PDFs/images will fail until Tesseract is installed."
    }

    # Assemble configuration cleanly (.env -> optional custom EnvFile -> optional .env.ollama)
    $mergedEnv = @{}
    if (Test-Path $paths.DefaultEnv) {
        foreach ($kv in (Read-IdpEnvFile $paths.DefaultEnv).GetEnumerator()) { $mergedEnv[$kv.Key] = $kv.Value }
    }
    if ($CustomEnvFile) {
        $resolvedCustom = if ([System.IO.Path]::IsPathRooted($CustomEnvFile)) { $CustomEnvFile } else { Join-Path $Root $CustomEnvFile }
        if (-not (Test-Path $resolvedCustom)) { throw "Specified env file not found: '$resolvedCustom'" }
        foreach ($kv in (Read-IdpEnvFile $resolvedCustom).GetEnumerator()) { $mergedEnv[$kv.Key] = $kv.Value }
    }
    if ($EnableAI) {
        if (Test-Path $paths.OllamaEnv) {
            foreach ($kv in (Read-IdpEnvFile $paths.OllamaEnv).GetEnumerator()) { $mergedEnv[$kv.Key] = $kv.Value }
        } else {
            Write-Warning "'.env.ollama' not found; applying safe default Ollama preset for localhost:11434 (qwen2.5:3b)."
            $mergedEnv["AI_EXTRACTION_ENABLED"] = "true"
            $mergedEnv["AI_PROVIDER"] = "ollama"
            $mergedEnv["AI_BASE_URL"] = "http://localhost:11434/v1"
            $mergedEnv["AI_MODEL"] = "qwen2.5:3b"
            $mergedEnv["AI_DEFAULT_MODE"] = "hybrid"
            $mergedEnv["AI_ALLOW_EXTERNAL_PROVIDERS"] = "false"
        }
    }

    $mysqlHost = if ($mergedEnv.ContainsKey("MYSQL_HOST")) { $mergedEnv["MYSQL_HOST"] } else { "127.0.0.1" }
    $mysqlPort = if ($mergedEnv.ContainsKey("MYSQL_PORT")) { [int]$mergedEnv["MYSQL_PORT"] } else { 3306 }
    if (-not (Test-IdpTcpPort -TargetHost $mysqlHost -Port $mysqlPort)) {
        throw "MySQL is not reachable at ${mysqlHost}:${mysqlPort}. Start the local MySQL 8 service and retry."
    }

    $apiPort = if ($mergedEnv.ContainsKey("APP_PORT")) { [int]$mergedEnv["APP_PORT"] } else { 8000 }
    $uiPort = 5173

    # Verify AI endpoint readiness when -AI is explicitly requested
    if ($EnableAI) {
        $aiUrl = if ($mergedEnv.ContainsKey("AI_BASE_URL") -and $mergedEnv["AI_BASE_URL"]) { $mergedEnv["AI_BASE_URL"] } else { "http://localhost:11434/v1" }
        $tagsUrl = ($aiUrl -replace '/v1/?$', '') + "/api/tags"
        try {
            $null = Invoke-WebRequest -Uri $tagsUrl -UseBasicParsing -TimeoutSec 3
        } catch {
            Write-Warning "Ollama endpoint '$tagsUrl' did not respond yet. Jobs will fall back safely to deterministic extraction until Ollama is running."
        }
    }

    # Check if tracked stack is already alive (idempotent check)
    $existing = Get-IdpNativeState -StateFile $paths.StateFile
    if ($existing) {
        $apiAlive = Test-IdpTrackedProcessAlive -Entry $existing.Api -ExpectedToken "uvicorn" -RepoRoot $Root
        $wrkAlive = Test-IdpTrackedProcessAlive -Entry $existing.Worker -ExpectedToken "app.worker" -RepoRoot $Root
        $uiAlive = Test-IdpTrackedProcessAlive -Entry $existing.Frontend -ExpectedToken "vite" -RepoRoot $Root
        if ($apiAlive -and $wrkAlive -and $uiAlive -and ([bool]$existing.AIEnabled -eq $EnableAI) -and (-not $CustomEnvFile)) {
            Write-Host "IDP native services are already running (API PID $($existing.Api.Pid), Worker PID $($existing.Worker.Pid), Frontend PID $($existing.Frontend.Pid))." -ForegroundColor Green
            if ($OpenBrowser) { Start-Process "http://127.0.0.1:$uiPort" }
            return
        }
        # Clean up any partial stale tracked leftovers before starting fresh
        Stop-IdpNative -Root $Root -Quiet $true
    }

    # Guard against unrelated port collisions before spawning anything
    foreach ($p in @($apiPort, $uiPort)) {
        $owners = @(Get-ListeningPortOwners -Port $p)
        if ($owners.Count -gt 0) {
            $desc = ($owners | ForEach-Object { "PID $($_.Pid) ($($_.Name))" }) -join ", "
            throw "Port $p is already in use by an untracked process: $desc. Stop that process cleanly or free port $p before starting."
        }
    }

    New-Item -ItemType Directory -Path $paths.LogsDir -Force | Out-Null

    # Apply merged environment temporarily to current process so child processes inherit it, then restore
    $savedEnv = @{}
    foreach ($k in $mergedEnv.Keys) {
        $savedEnv[$k] = [Environment]::GetEnvironmentVariable($k, "Process")
        [Environment]::SetEnvironmentVariable($k, [string]$mergedEnv[$k], "Process")
    }

    $apiProc = $null
    $wrkProc = $null
    $uiProc  = $null

    try {
        # Ensure DB schema is at Alembic head cleanly before launching API/worker
        Write-Host "Verifying Alembic migrations (head)..." -ForegroundColor Cyan
        Push-Location $paths.BackendDir
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            $migOut = & $paths.VenvPython -m alembic upgrade head 2>&1
            $migExit = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $prevEap
            Pop-Location
        }
        if ($migExit -ne 0) {
            throw "Alembic migration failed: $($migOut -join "`n")"
        }

        $apiOut = Join-Path $paths.LogsDir "api.out.log"
        $apiErr = Join-Path $paths.LogsDir "api.err.log"
        $wrkOut = Join-Path $paths.LogsDir "worker.out.log"
        $wrkErr = Join-Path $paths.LogsDir "worker.err.log"
        $uiOut  = Join-Path $paths.LogsDir "frontend.out.log"
        $uiErr  = Join-Path $paths.LogsDir "frontend.err.log"
        foreach ($lp in @($apiOut, $apiErr, $wrkOut, $wrkErr, $uiOut, $uiErr)) { Rotate-IdpLogIfLarge -LogPath $lp }

        Write-Host "Starting Backend API (127.0.0.1:$apiPort)..." -ForegroundColor Cyan
        $apiProc = Start-Process -FilePath $paths.VenvPython `
            -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$apiPort") `
            -WorkingDirectory $paths.BackendDir `
            -RedirectStandardOutput $apiOut -RedirectStandardError $apiErr `
            -WindowStyle Hidden -PassThru

        if (-not (Wait-IdpHttpReady -Url "http://127.0.0.1:$apiPort/health" -TimeoutSeconds 45 -BodyValidator { param($b) $b -match '"database_connected"\s*:\s*true' })) {
            throw "Backend API failed readiness check on http://127.0.0.1:$apiPort/health. See '$apiErr'."
        }

        Write-Host "Starting Background Worker..." -ForegroundColor Cyan
        $wrkConcurrency = if ($mergedEnv.ContainsKey("WORKER_CONCURRENCY")) { $mergedEnv["WORKER_CONCURRENCY"] } else { "2" }
        $wrkPoll = if ($mergedEnv.ContainsKey("JOB_POLL_INTERVAL_SECONDS")) { $mergedEnv["JOB_POLL_INTERVAL_SECONDS"] } else { "1.0" }
        $wrkProc = Start-Process -FilePath $paths.VenvPython `
            -ArgumentList @("-m", "app.worker", "--concurrency", "$wrkConcurrency", "--poll-interval", "$wrkPoll") `
            -WorkingDirectory $paths.BackendDir `
            -RedirectStandardOutput $wrkOut -RedirectStandardError $wrkErr `
            -WindowStyle Hidden -PassThru

        Start-Sleep -Seconds 1
        if ($wrkProc.HasExited) {
            throw "Background worker exited prematurely (code $($wrkProc.ExitCode)). See '$wrkErr'."
        }

        Write-Host "Starting Frontend Vite server (127.0.0.1:$uiPort)..." -ForegroundColor Cyan
        $uiProc = Start-Process -FilePath $nodeCmd.Source `
            -ArgumentList @($paths.ViteEntry, "--host", "127.0.0.1", "--port", "$uiPort", "--strictPort") `
            -WorkingDirectory $paths.FrontendDir `
            -RedirectStandardOutput $uiOut -RedirectStandardError $uiErr `
            -WindowStyle Hidden -PassThru

        if (-not (Wait-IdpHttpReady -Url "http://127.0.0.1:$uiPort/" -TimeoutSeconds 30)) {
            throw "Frontend server failed readiness check on http://127.0.0.1:$uiPort/. See '$uiErr'."
        }

        $state = [ordered]@{
            Mode      = "native"
            RepoRoot  = $Root
            AIEnabled = $EnableAI
            StartedAt = (Get-Date).ToString("o")
            Api       = @{ Pid = $apiProc.Id; Port = $apiPort; RepoRoot = $Root }
            Worker    = @{ Pid = $wrkProc.Id; RepoRoot = $Root }
            Frontend  = @{ Pid = $uiProc.Id; Port = $uiPort; RepoRoot = $Root }
        }
        $state | ConvertTo-Json -Depth 4 | Set-Content -Path $paths.StateFile -Encoding UTF8

        $modeDesc = if ($EnableAI) { "Hybrid / Ollama AI Enabled" } else { "Deterministic / Rule-Based (AI Disabled)" }
        Write-Host "IDP Platform READY [$modeDesc]:" -ForegroundColor Green
        Write-Host "  Frontend : http://127.0.0.1:$uiPort"
        Write-Host "  API      : http://127.0.0.1:$apiPort/health"
        Write-Host "  PIDs     : API=$($apiProc.Id), Worker=$($wrkProc.Id), Frontend=$($uiProc.Id)"

        if ($OpenBrowser) {
            Start-Process "http://127.0.0.1:$uiPort"
        }
    } catch {
        # Roll back any half-started owned processes cleanly on failure
        foreach ($pObj in @($apiProc, $wrkProc, $uiProc)) {
            if ($pObj -and -not $pObj.HasExited) {
                Stop-Process -Id $pObj.Id -Force -ErrorAction SilentlyContinue
            }
        }
        throw
    } finally {
        foreach ($k in $savedEnv.Keys) {
            [Environment]::SetEnvironmentVariable($k, $savedEnv[$k], "Process")
        }
    }
}

function Stop-IdpNative {
    param([string]$Root, [bool]$Quiet = $false)
    $paths = Get-IdpRuntimePaths -Root $Root
    $state = Get-IdpNativeState -StateFile $paths.StateFile
    if (-not $state) {
        if (-not $Quiet) { Write-Host "No tracked native IDP services running." -ForegroundColor Yellow }
        return
    }

    $targets = @(
        @{ Label = "Frontend"; Entry = $state.Frontend; Token = "vite" },
        @{ Label = "Worker";   Entry = $state.Worker;   Token = "app.worker" },
        @{ Label = "API";      Entry = $state.Api;      Token = "uvicorn" }
    )

    foreach ($t in $targets) {
        if (Test-IdpTrackedProcessAlive -Entry $t.Entry -ExpectedToken $t.Token -RepoRoot $Root) {
            $procId = [int]$t.Entry.Pid
            # Stop any direct child runtime spawned by a Windows venv python.exe redirector stub
            $children = Get-CimInstance Win32_Process -Filter "ParentProcessId = $procId" -ErrorAction SilentlyContinue
            foreach ($child in @($children)) {
                if ($child.CommandLine -and ($child.CommandLine -match [regex]::Escape($t.Token))) {
                    Stop-Process -Id ([int]$child.ProcessId) -Force -ErrorAction SilentlyContinue
                }
            }
            Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
            if (-not $Quiet) { Write-Host "Stopped $($t.Label) (PID $procId)." -ForegroundColor Cyan }
        }
    }

    Remove-Item -Path $paths.StateFile -Force -ErrorAction SilentlyContinue
    if (-not $Quiet) { Write-Host "Native IDP services stopped." -ForegroundColor Green }
}

function Get-IdpNativeStatus {
    param([string]$Root)
    $paths = Get-IdpRuntimePaths -Root $Root
    $state = Get-IdpNativeState -StateFile $paths.StateFile
    Write-Host "=== Native Mode Status ===" -ForegroundColor Cyan
    if (-not $state) {
        Write-Host "  State File : Not active"
    } else {
        $apiAlive = Test-IdpTrackedProcessAlive -Entry $state.Api -ExpectedToken "uvicorn" -RepoRoot $Root
        $wrkAlive = Test-IdpTrackedProcessAlive -Entry $state.Worker -ExpectedToken "app.worker" -RepoRoot $Root
        $uiAlive  = Test-IdpTrackedProcessAlive -Entry $state.Frontend -ExpectedToken "vite" -RepoRoot $Root
        Write-Host "  Started At : $($state.StartedAt) (AI=$($state.AIEnabled))"
        Write-Host "  API        : PID=$($state.Api.Pid) Running=$apiAlive Port=$($state.Api.Port)"
        Write-Host "  Worker     : PID=$($state.Worker.Pid) Running=$wrkAlive"
        Write-Host "  Frontend   : PID=$($state.Frontend.Pid) Running=$uiAlive Port=$($state.Frontend.Port)"
    }

    try {
        $h = Invoke-RestMethod -Uri "http://127.0.0.1:8000/health" -TimeoutSec 2
        Write-Host "  /health    : status=$($h.status) db=$($h.database_connected) ocr=$($h.ocr_available) ai=$($h.ai_enabled)" -ForegroundColor Green
    } catch {
        Write-Host "  /health    : Unreachable" -ForegroundColor DarkGray
    }
}

function Start-IdpDocker {
    param(
        [string]$Root,
        [bool]$EnableAI = $false,
        [bool]$BuildImages = $false,
        [bool]$OpenBrowser = $true,
        [string]$CustomEnvFile = ""
    )
    $null = Assert-DockerAvailable
    $paths = Get-IdpRuntimePaths -Root $Root
    $envPath = if ($CustomEnvFile) {
        if ([System.IO.Path]::IsPathRooted($CustomEnvFile)) { $CustomEnvFile } else { Join-Path $Root $CustomEnvFile }
    } else {
        $paths.DockerEnv
    }
    if (-not (Test-Path $envPath)) {
        throw @"
Docker environment file not found: '$envPath'.
Initialize it cleanly first:
  Copy-Item .env.docker.example .env.docker
Then set a strong random SECRET_KEY and database passwords inside .env.docker.
"@
    }

    $envVars = Read-IdpEnvFile -Path $envPath
    if ($envVars["SECRET_KEY"] -match "^REPLACE_WITH_") {
        throw "SECRET_KEY in '$envPath' still contains a placeholder value. Generate a 32+ char random secret before starting Docker deployment."
    }

    $saved = @{}
    if ($EnableAI) {
        $aiOverrides = @{
            AI_EXTRACTION_ENABLED       = "True"
            AI_PROVIDER                 = "ollama"
            AI_BASE_URL                 = "http://host.docker.internal:11434/v1"
            AI_MODEL                    = if ($envVars.ContainsKey("AI_MODEL") -and $envVars["AI_MODEL"]) { $envVars["AI_MODEL"] } else { "qwen2.5:3b" }
            AI_DEFAULT_MODE             = "hybrid"
            AI_TRUSTED_LOCAL_HOSTS      = "host.docker.internal"
            AI_ALLOW_EXTERNAL_PROVIDERS = "False"
        }
        foreach ($k in $aiOverrides.Keys) {
            $saved[$k] = [Environment]::GetEnvironmentVariable($k, "Process")
            [Environment]::SetEnvironmentVariable($k, $aiOverrides[$k], "Process")
        }
    }

    $prevEap = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        $args = @("compose", "--env-file", $envPath, "-f", $paths.ComposeFile, "up", "-d")
        if ($BuildImages) { $args += "--build" }
        & docker @args
        $upExit = $LASTEXITCODE
        $ErrorActionPreference = $prevEap
        if ($upExit -ne 0) { throw "docker compose up failed with exit code $upExit." }

        $uiPort = if ($envVars.ContainsKey("FRONTEND_HOST_PORT")) { [int]$envVars["FRONTEND_HOST_PORT"] } else { 5173 }
        $apiPort = if ($envVars.ContainsKey("API_HOST_PORT")) { [int]$envVars["API_HOST_PORT"] } else { 8000 }
        if (-not (Wait-IdpHttpReady -Url "http://127.0.0.1:$apiPort/health" -TimeoutSeconds 60 -BodyValidator { param($b) $b -match '"database_connected"\s*:\s*true' })) {
            throw "Containerized API did not become healthy within timeout."
        }
        if (-not (Wait-IdpHttpReady -Url "http://127.0.0.1:$uiPort/" -TimeoutSeconds 30)) {
            throw "Containerized frontend did not become healthy within timeout."
        }
        Write-Host "Docker IDP stack READY at http://127.0.0.1:$uiPort" -ForegroundColor Green
        if ($OpenBrowser) { Start-Process "http://127.0.0.1:$uiPort" }
    } finally {
        $ErrorActionPreference = $prevEap
        foreach ($k in $saved.Keys) {
            [Environment]::SetEnvironmentVariable($k, $saved[$k], "Process")
        }
    }
}

function Stop-IdpDocker {
    param([string]$Root)
    $null = Assert-DockerAvailable
    $paths = Get-IdpRuntimePaths -Root $Root
    $envArgs = if (Test-Path $paths.DockerEnv) { @("--env-file", $paths.DockerEnv) } else { @() }
    # Never pass -v here so persistent DB and document storage volumes are preserved
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & docker compose @envArgs -f $paths.ComposeFile down
        $downExit = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevEap
    }
    if ($downExit -ne 0) { throw "docker compose down failed with exit code $downExit." }
}

function Get-IdpDockerStatus {
    param([string]$Root)
    Write-Host "=== Docker Mode Status ===" -ForegroundColor Cyan
    $dockerExe = Resolve-IdpDockerExecutable
    if (-not $dockerExe) {
        Write-Host "  Docker CLI : Not installed" -ForegroundColor Yellow
        return
    }
    $paths = Get-IdpRuntimePaths -Root $Root
    $envArgs = if (Test-Path $paths.DockerEnv) { @("--env-file", $paths.DockerEnv) } else { @() }
    & $dockerExe compose @envArgs -f $paths.ComposeFile ps
}
