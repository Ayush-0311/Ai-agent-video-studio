param([switch]$SkipModels)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonExe = Join-Path $projectRoot 'backend\.venv\Scripts\python.exe'
Set-Location -LiteralPath $projectRoot
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Refresh-SetupPath {
    $env:PATH = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
        [Environment]::GetEnvironmentVariable('Path', 'User') + ';' + $env:PATH
}
function Install-Prerequisite([string]$package) {
    if (!(Get-Command winget.exe -ErrorAction SilentlyContinue)) {
        throw "Windows App Installer (winget) is missing. Install App Installer from Microsoft Store, then rerun SETUP. Required package: $package"
    }
    Write-Host "Installing $package using Windows Package Manager..."
    & winget.exe install --id $package --exact --source winget --silent --accept-package-agreements --accept-source-agreements --disable-interactivity
    if ($LASTEXITCODE -ne 0) { throw "Installation failed for $package (exit $LASTEXITCODE). Rerun SETUP after resolving the message above." }
    Refresh-SetupPath
}
function Find-Python {
    $candidates = @($pythonExe)
    $candidates += Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe'
    $command = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($command) { $candidates += $command.Source }
    foreach ($candidate in $candidates) {
        if ((Test-Path -LiteralPath $candidate) -and $candidate -notlike '*\WindowsApps\python.exe') {
            & $candidate -c 'import sys; sys.exit(0 if (3,11) <= sys.version_info[:2] <= (3,14) and sys.maxsize > 2**32 else 1)' 2>$null
            if ($LASTEXITCODE -eq 0) { return $candidate }
        }
    }
    return $null
}
function Ensure-FFmpeg {
    & $pythonExe (Join-Path $projectRoot 'scripts\prepare_media.py')
    if ($LASTEXITCODE -ne 0) { throw 'Media tool setup failed. Check internet access and rerun setup.' }
}

$setupLock = New-Object System.Threading.Mutex($false, 'Local\SmartEditFirstTimeSetup')
$lockAcquired = $false
try {
    try { $lockAcquired = $setupLock.WaitOne(0) }
    catch [System.Threading.AbandonedMutexException] { $lockAcquired = $true }
    if (!$lockAcquired) { throw 'Another SmartEdit SETUP is already running.' }
    Write-Host '[1/6] Preparing Python and Node.js...'
    $bootstrapPython = Find-Python
    if (!$bootstrapPython) { Install-Prerequisite 'Python.Python.3.11'; $bootstrapPython = Find-Python }
    if (!$bootstrapPython) { throw 'Python was not found after installation. Reopen SETUP.' }
    if ((Test-Path -LiteralPath $pythonExe) -and $bootstrapPython -ne $pythonExe) {
        & $bootstrapPython -m venv (Join-Path $projectRoot 'backend\.venv')
        if ($LASTEXITCODE -ne 0) { throw 'Could not repair the copied virtual environment.' }
    }
    if (!(Get-Command node.exe -ErrorAction SilentlyContinue) -or !(Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
        Install-Prerequisite 'OpenJS.NodeJS.LTS'
    }
    if (!(Get-Command npm.cmd -ErrorAction SilentlyContinue)) { throw 'Node.js/npm is unavailable. Reopen SETUP after installation.' }
    Write-Host '[2/6] Installing backend dependencies...'
    if (!(Test-Path -LiteralPath $pythonExe)) {
        & $bootstrapPython -m venv (Join-Path $projectRoot 'backend\.venv')
        if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python environment.' }
    }
    & $pythonExe -m pip install --disable-pip-version-check -r (Join-Path $projectRoot 'backend\requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Backend dependency installation failed. Rerun SETUP to reuse downloaded packages.' }
    Write-Host '[3/6] Installing desktop dependencies...'
    & npm.cmd install --prefer-offline --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw 'Desktop dependency installation failed.' }
    Write-Host '[4/6] Preparing FFmpeg and FFprobe...'
    Ensure-FFmpeg
    Write-Host '[5/6] Preparing local speech model and fonts...'
    if (!$SkipModels) {
        & $pythonExe (Join-Path $PSScriptRoot 'prepare_local_models.py')
        if ($LASTEXITCODE -ne 0) { throw 'Local model preparation failed. Rerun SETUP to resume.' }
    }
    if (!(Test-Path -LiteralPath (Join-Path $env:WINDIR 'Fonts\Nirmala.ttf'))) {
        Write-Warning 'Nirmala UI is missing. Hindi text rendering may require Windows supplemental fonts.'
    }
    Write-Host '[6/6] Checking installed tools...'
    & $pythonExe (Join-Path $PSScriptRoot 'check_install.py')
    if ($LASTEXITCODE -ne 0) { throw 'Installation check failed.' }
    Write-Host 'SETUP COMPLETE. Run 2. LAUNCH SmartEdit, then Create from prompt > This PC.'
    Write-Host 'Review local AI storage and click Install and start. Colab is optional.'
} catch {
    Write-Host "SETUP FAILED: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
} finally {
    if ($lockAcquired) { $setupLock.ReleaseMutex() }
    $setupLock.Dispose()
}
