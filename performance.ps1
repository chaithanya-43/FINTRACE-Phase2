param([ValidateRange(5, 100)][int]$Samples = 10)

$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'start.ps1') -PrepareOnly -TestDependencies
Push-Location $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath '.local/performance-tools/node_modules/puppeteer-core/package.json')) {
        & npm.cmd install --prefix .local/performance-tools --no-save --no-package-lock puppeteer-core@26.3.0
        if ($LASTEXITCODE -ne 0) { throw 'Could not install the browser benchmark driver.' }
    }
    & .\.venv\Scripts\python.exe tests/benchmark_nfr.py --samples $Samples
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}
