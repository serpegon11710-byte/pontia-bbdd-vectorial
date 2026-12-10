# This script is used to run uv with a cache directory on the same drive as the current working directory,
# so it handles hardlinks instead of copying on local environment path
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$SyncArgs = @()
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# Use the drive where the script is launched (current working directory).
$cwd = (Get-Location).Path
$driveRoot = [System.IO.Path]::GetPathRoot($cwd)
if (-not $driveRoot) {
    throw "Could not determine drive root from current directory: $cwd"
}

# Keep uv cache on the same drive to allow hardlink mode when possible.
$cacheDir = Join-Path $driveRoot ".uv-cache"
if (-not (Test-Path -Path $cacheDir)) {
    New-Item -ItemType Directory -Path $cacheDir | Out-Null
}

$env:UV_CACHE_DIR = $cacheDir

Write-Host "UV_CACHE_DIR=$env:UV_CACHE_DIR"
Write-Host "Running: uv sync $($SyncArgs -join ' ')"

# uv writes its progress to stderr. In Windows PowerShell 5.1, when the caller
# redirects stderr, each line becomes an error record, and "Stop" would abort
# the script before uv finishes. Decide only by uv's exit code.
$ErrorActionPreference = "Continue"
& uv sync @SyncArgs
$exitCode = $LASTEXITCODE
$ErrorActionPreference = "Stop"
if ($exitCode -ne 0) {
    exit $exitCode
}
