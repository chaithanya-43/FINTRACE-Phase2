param([switch]$Browser)

$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'start.ps1') -PrepareOnly -TestDependencies
Push-Location $PSScriptRoot
try {
    New-Item -ItemType Directory -Force -Path '.local/nfr' | Out-Null
    & .\.venv\Scripts\python.exe -m pytest --cov=backend --cov-fail-under=60 --cov-report=term-missing `
        --cov-report=html:.local/nfr/coverage-html --cov-report=xml:.local/nfr/coverage.xml `
        --junitxml=.local/nfr/tests.xml
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    if ($Browser) {
        if (-not (Test-Path '.local/r5-tools/node_modules/lighthouse/package.json') -or
            -not (Test-Path '.local/r5-tools/node_modules/puppeteer-core/package.json')) {
            & npm.cmd install --prefix .local/r5-tools --no-save --no-package-lock lighthouse@13.9.1 puppeteer-core@26.3.0
            if ($LASTEXITCODE -ne 0) { throw 'Could not install the browser accessibility tools.' }
        }
        & .\.venv\Scripts\python.exe tests/browser_nfr.py
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
} finally {
    Pop-Location
}
