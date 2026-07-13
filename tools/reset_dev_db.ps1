param(
    [switch]$SeedDemo,
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$InstanceDir = Join-Path $ProjectRoot "instance"
$DatabasePath = Join-Path $InstanceDir "app.db"
$DemoResultsPath = Join-Path $InstanceDir "demo_pod_results.json"

Write-Warning "This permanently deletes the Atlas development database and local demo Pod results: $DatabasePath"
if (-not $Force) {
    $confirmation = Read-Host 'Type RESET to continue'
    if ($confirmation -ne "RESET") {
        Write-Host "Database reset cancelled."
        exit 0
    }
}

$venvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (Test-Path -LiteralPath $venvPython) {
    $python = $venvPython
    $pythonArgs = @()
} else {
    $python = (Get-Command py -ErrorAction Stop).Source
    $pythonArgs = @("-3")
}

if (Test-Path -LiteralPath $DatabasePath) {
    $resolvedDatabase = (Resolve-Path -LiteralPath $DatabasePath).Path
    $resolvedInstance = (Resolve-Path -LiteralPath $InstanceDir).Path.TrimEnd("\")
    if (-not $resolvedDatabase.StartsWith(
        $resolvedInstance + "\",
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        throw "Unsafe database path: $resolvedDatabase"
    }
    Remove-Item -LiteralPath $resolvedDatabase -Force
}

# WAL mode leaves sidecar files next to the database; stale ones must not
# survive a reset (they can contain data from the deleted database).
foreach ($sidecar in @("$DatabasePath-wal", "$DatabasePath-shm")) {
    if (Test-Path -LiteralPath $sidecar) {
        Remove-Item -LiteralPath $sidecar -Force
    }
}

if (Test-Path -LiteralPath $DemoResultsPath) {
    $resolvedDemoResults = (Resolve-Path -LiteralPath $DemoResultsPath).Path
    $resolvedInstance = (Resolve-Path -LiteralPath $InstanceDir).Path.TrimEnd("\")
    if (-not $resolvedDemoResults.StartsWith(
        $resolvedInstance + "\",
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        throw "Unsafe demo-results path: $resolvedDemoResults"
    }
    Remove-Item -LiteralPath $resolvedDemoResults -Force
}

Push-Location $ProjectRoot
try {
    & $python @pythonArgs -c "from Backend.app import create_app; create_app(); print('Atlas development database recreated.')"
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to recreate the development database."
    }
    if ($SeedDemo) {
        & $python @pythonArgs "tools\seed_demo_data.py"
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to seed demo data."
        }
    }
} finally {
    Pop-Location
}
