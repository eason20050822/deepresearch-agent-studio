#requires -Version 5.1
[CmdletBinding()]
param(
    [switch]$NoBrowser,
    [switch]$SmokeTest,
    [switch]$SkipInstall
)

# ASCII keeps this entry point readable by both Windows PowerShell 5.1 and PowerShell 7.
$ErrorActionPreference = 'Stop'
$previousUtf8 = $env:PYTHONUTF8
Push-Location -LiteralPath $PSScriptRoot
try {
    $env:PYTHONUTF8 = '1'
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (-not (Get-Command node.exe -ErrorAction SilentlyContinue)) {
        throw 'Install Node.js 22.12+ (24 LTS recommended) and npm first.'
    }
    $nodeVersion = [version](& node.exe -p 'process.versions.node')
    $supported20 = $nodeVersion.Major -eq 20 -and $nodeVersion.Minor -ge 19
    if (-not $supported20 -and $nodeVersion -lt [version]'22.12.0') {
        throw 'Vite requires Node.js 20.19+ on the 20.x line, or 22.12+.'
    }

    if (-not (Test-Path -LiteralPath $python)) {
        if ($SkipInstall) { throw 'Missing .venv. Run without -SkipInstall once.' }
        Write-Host '[1/3] Creating a project virtual environment...'
        if (Get-Command py.exe -ErrorAction SilentlyContinue) {
            & py.exe -3 -m venv .venv
        } elseif (Get-Command python.exe -ErrorAction SilentlyContinue) {
            & python.exe -m venv .venv
        } else {
            throw 'Install Python 3.10+ with venv and pip first.'
        }
        if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python virtual environment.' }
    }
    & $python -c 'import sys; sys.exit(sys.version_info < (3, 10))'
    if ($LASTEXITCODE -ne 0) { throw 'The project .venv needs Python 3.10 or newer.' }

    if (-not $SkipInstall) {
        # A matching dependency stamp keeps subsequent starts offline.
        $pipStamp = '.venv\.studio-requirements'
        $pipHash = ((Get-FileHash -LiteralPath 'requirements.txt', 'requirements-dev.txt').Hash -join '-')
        if (-not (Test-Path -LiteralPath $pipStamp) -or (Get-Content -LiteralPath $pipStamp) -ne $pipHash) {
            Write-Host '[1/3] Installing Python dependencies...'
            & $python -m pip install --disable-pip-version-check -r requirements-dev.txt
            if ($LASTEXITCODE -ne 0) { throw 'Python dependency installation failed.' }
            Set-Content -LiteralPath $pipStamp -Value $pipHash -Encoding Ascii
        }

        $npmStamp = 'frontend\node_modules\.studio-lock'
        $npmHash = ((Get-FileHash -LiteralPath 'frontend\package.json', 'frontend\package-lock.json').Hash -join '-')
        if (-not (Test-Path -LiteralPath 'frontend\node_modules\vite\bin\vite.js') -or
            -not (Test-Path -LiteralPath $npmStamp) -or (Get-Content -LiteralPath $npmStamp) -ne $npmHash) {
            Write-Host '[2/3] Installing the locked frontend dependencies...'
            & npm.cmd --prefix frontend ci --include=dev --no-audit --no-fund
            if ($LASTEXITCODE -ne 0) { throw 'npm ci failed. Check Node.js and registry connectivity.' }
            Set-Content -LiteralPath $npmStamp -Value $npmHash -Encoding Ascii
        }
    }
    Write-Host '[3/3] Starting DeepResearch Studio...'
    $studioArgs = @('-m', 'scripts.serve')
    if ($NoBrowser) { $studioArgs += '--no-browser' }
    if ($SmokeTest) { $studioArgs += '--smoke-test' }
    & $python @studioArgs
    if ($LASTEXITCODE -ne 0) { throw 'Studio exited with an error. See the messages above.' }
} finally {
    $env:PYTHONUTF8 = $previousUtf8
    Pop-Location
}
