param(
    [string]$HostUrl = "http://127.0.0.1:8000",
    [string[]]$Steps = @("50", "100"),
    [int]$SpawnRate = 5,
    [string]$Duration = "30s",
    [double]$MaxFailRatio = 0.01,
    [double]$MaxP95Ms = 500,
    [double]$MinRps = 0,
    [string]$OutputDir = "reports",
    [double]$WaitMin = 0,
    [double]$WaitMax = 0,
    [switch]$SkipDbChecks,
    [switch]$KeepRaw
)

$ErrorActionPreference = "Stop"

[int[]]$ParsedSteps = $Steps | ForEach-Object { $_ -split "," } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne "" } | ForEach-Object { [int]$_ }
if (-not $ParsedSteps -or $ParsedSteps.Count -eq 0) {
    Write-Error "Provide at least one positive integer user step via -Steps."
    exit 1
}

# Resolve Python with Locust installed
$PythonExe = if (Test-Path ".venv\Scripts\python.exe") { ".venv\Scripts\python.exe" } else { "python" }
& $PythonExe -c "import locust" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Error "Locust is not installed in '$PythonExe'. Install it with: $PythonExe -m pip install locust"
    exit 1
}

# Verify target server is reachable before benchmarking
try {
    $null = Invoke-WebRequest -Uri "$HostUrl/" -UseBasicParsing -TimeoutSec 5
} catch {
    Write-Error "Server at $HostUrl is not reachable. Start it first (e.g., 'docker compose up --build -d web' or Uvicorn without --reload)."
    exit 1
}

$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
$ReportPath = Join-Path $OutputDir "performance_report_$Timestamp.html"
$RawDir = if ($KeepRaw) { Join-Path $OutputDir "raw_$Timestamp" } else { Join-Path $env:TEMP "pm_bench_$Timestamp" }
New-Item -ItemType Directory -Path $RawDir -Force | Out-Null

Write-Host "=== Benchmark Run: $Timestamp ==="
Write-Host "Host: $HostUrl | Steps: $($ParsedSteps -join ', ') users | SpawnRate: $SpawnRate/s | Duration/step: $Duration | ThinkTime: ${WaitMin}-${WaitMax}s"
Write-Host "SLA: MaxFailRatio=$MaxFailRatio | MaxP95Ms=${MaxP95Ms}ms | MinRps=$MinRps"
Write-Host "Single Report Output: $ReportPath`n"

# Optional DB checks if Docker Compose PostgreSQL service is running
$DbRunning = $false
$DbCountsBefore = ""
$DbCountsAfter = ""
$ExplainOutput = ""
$DockerStats = ""

if (-not $SkipDbChecks -and (Get-Command docker -ErrorAction SilentlyContinue)) {
    $runningServices = & docker compose ps --status running --services 2>$null
    if ($LASTEXITCODE -eq 0 -and ($runningServices -contains "db")) {
        $DbRunning = $true
        $DbCountsBefore = (& docker compose exec -T db psql -U project_manager -d project_manager -t -A -c `
            "SELECT 'users=' || (SELECT count(*) FROM users) || ', projects=' || (SELECT count(*) FROM projects) || ', tasks=' || (SELECT count(*) FROM tasks);" 2>$null) -join "`n"
    }
}

$env:PERF_WAIT_MIN = "$WaitMin"
$env:PERF_WAIT_MAX = "$WaitMax"
$env:PERF_ENFORCE_SLA = "1"
$env:PERF_MAX_FAIL_RATIO = "$MaxFailRatio"
$env:PERF_MAX_P95_MS = "$MaxP95Ms"
$env:PERF_MIN_RPS = "$MinRps"

$StepMeta = @()
$Results = @()
$AnySlaFailed = $false

try {
    foreach ($Users in $ParsedSteps) {
        $StepPrefix = Join-Path $RawDir "step_${Users}u"

        Write-Host "--- Running step: $Users users for $Duration ---"
        & $PythonExe -m locust -f "testing\locustfile.py" `
            --host $HostUrl `
            --headless `
            -u $Users `
            -r $SpawnRate `
            -t $Duration `
            --csv $StepPrefix

        $StepPassed = ($LASTEXITCODE -eq 0)
        if (-not $StepPassed) {
            $AnySlaFailed = $true
        }
        $StepMeta += @{ users = $Users; passed = $StepPassed }

        if ($DbRunning -and $Users -eq $ParsedSteps[-1]) {
            $DockerStats = (& docker stats --no-stream --format "table {{.Name}}`t{{.CPUPerc}}`t{{.MemUsage}}`t{{.NetIO}}" 2>$null) -join "`n"
        }

        $StatsCsv = "${StepPrefix}_stats.csv"
        if (Test-Path $StatsCsv) {
            $Agg = Import-Csv $StatsCsv | Where-Object { $_.Name -eq "Aggregated" } | Select-Object -First 1
            if ($Agg) {
                $ReqCount = [int]$Agg.'Request Count'
                $FailCount = [int]$Agg.'Failure Count'
                $FailPct = if ($ReqCount -gt 0) { [math]::Round(($FailCount / $ReqCount) * 100, 2) } else { 0 }
                $Results += [PSCustomObject]@{
                    Users    = $Users
                    Requests = $ReqCount
                    Failures = $FailCount
                    FailPct  = "$FailPct%"
                    RPS      = [math]::Round([double]$Agg.'Requests/s', 2)
                    P50Ms    = $Agg.'50%'
                    P95Ms    = $Agg.'95%'
                    P99Ms    = $Agg.'99%'
                    MaxMs    = $Agg.'Max Response Time'
                    SLA      = if ($StepPassed) { "PASS" } else { "FAIL" }
                }
            }
        }
    }

    if ($DbRunning) {
        $DbCountsAfter = (& docker compose exec -T db psql -U project_manager -d project_manager -t -A -c `
            "SELECT 'users=' || (SELECT count(*) FROM users) || ', projects=' || (SELECT count(*) FROM projects) || ', tasks=' || (SELECT count(*) FROM tasks);" 2>$null) -join "`n"

        $ExplainQueries = @(
            "EXPLAIN ANALYZE SELECT id, email FROM users WHERE email = 'nonexistent@example.com';",
            "EXPLAIN ANALYZE SELECT id, title FROM projects WHERE owner_id = 1;",
            "EXPLAIN ANALYZE SELECT id, title FROM tasks WHERE project_id = 1;"
        )
        $ExplainLines = @()
        foreach ($q in $ExplainQueries) {
            $ExplainLines += "> $q"
            $ExplainLines += (& docker compose exec -T db psql -U project_manager -d project_manager -c $q 2>$null)
            $ExplainLines += ""
        }
        $ExplainOutput = $ExplainLines -join "`n"
    }

    $MetaPath = Join-Path $RawDir "meta.json"
    @{
        timestamp      = $Timestamp
        host           = $HostUrl
        spawn_rate     = $SpawnRate
        duration       = $Duration
        max_p95_ms     = $MaxP95Ms
        raw_dir        = $RawDir
        steps          = $StepMeta
        db_before      = $DbCountsBefore
        db_after       = $DbCountsAfter
        docker_stats   = $DockerStats
        explain_output = $ExplainOutput
    } | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 $MetaPath

    & $PythonExe "testing\generate_report.py" --meta-json $MetaPath --output $ReportPath
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to generate HTML report."
    }
} finally {
    if (-not $KeepRaw -and (Test-Path $RawDir)) {
        Remove-Item -Path $RawDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}

Write-Host "`n=== Benchmark Summary ==="
$Results | Format-Table -AutoSize
Write-Host "Single self-contained report with graphs written to: $ReportPath"

if ($AnySlaFailed) {
    Write-Error "One or more benchmark steps failed SLA thresholds. See $ReportPath for details."
    exit 1
}
