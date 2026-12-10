param(
    [Parameter(Mandatory = $true, ValueFromRemainingArguments = $true)]
    [string[]]$InstallArgs
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$cwd = (Get-Location).Path
$driveRoot = [System.IO.Path]::GetPathRoot($cwd)
if (-not $driveRoot) {
    throw "Could not determine drive root from current directory: $cwd"
}

$cacheDir = Join-Path $driveRoot ".uv-cache"
if (-not (Test-Path -Path $cacheDir)) {
    New-Item -ItemType Directory -Path $cacheDir | Out-Null
}

$env:UV_CACHE_DIR = $cacheDir

Write-Host "UV_CACHE_DIR=$env:UV_CACHE_DIR"
Write-Host "Running: uv pip install $($InstallArgs -join ' ')"

# uv writes its progress to stderr. In Windows PowerShell 5.1, when the caller
# redirects stderr, each line becomes an error record, and "Stop" would abort
# the script before uv finishes. Decide only by uv's exit code.
$ErrorActionPreference = "Continue"
& uv pip install @InstallArgs
$exitCode = $LASTEXITCODE
$ErrorActionPreference = "Stop"
if ($exitCode -ne 0) {
    exit $exitCode
}