$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvPath = Join-Path $ProjectRoot ".voice"
$RequirementsPath = Join-Path $ProjectRoot "requirements.txt"

function Get-StorePython311 {
    $package = Get-AppxPackage PythonSoftwareFoundation.Python.3.11 -ErrorAction SilentlyContinue
    if ($null -eq $package -or [string]::IsNullOrWhiteSpace($package.InstallLocation)) {
        return $null
    }

    $python = Join-Path $package.InstallLocation "python.exe"
    if (Test-Path -LiteralPath $python) {
        return $python
    }

    return $null
}

function Test-Python {
    param([string]$PythonPath)

    try {
        $version = & $PythonPath --version 2>&1
        if ($LASTEXITCODE -ne 0) {
            return $false
        }

        return ($version -join " ") -match "Python 3\.11"
    } catch {
        return $false
    }
}

function Get-UsablePython {
    $candidates = @()

    $storePython = Get-StorePython311
    if ($storePython) {
        $candidates += $storePython
    }

    $commands = @("python", "python3", "python3.11")
    foreach ($command in $commands) {
        $resolved = Get-Command $command -ErrorAction SilentlyContinue
        if ($resolved) {
            $candidates += $resolved.Source
        }
    }

    $windowsApps = Join-Path $env:USERPROFILE "AppData\Local\Microsoft\WindowsApps"
    $candidates += Join-Path $windowsApps "python.exe"
    $candidates += Join-Path $windowsApps "python3.11.exe"

    foreach ($candidate in ($candidates | Select-Object -Unique)) {
        if ((Test-Path -LiteralPath $candidate) -and (Test-Python $candidate)) {
            return $candidate
        }
    }

    return $null
}

$Python = Get-UsablePython
if (-not $Python) {
    throw "Python 3.11 was not found. Install Python 3.11 first, then run this script again."
}

Write-Host "Using Python: $Python"
& $Python --version

if (-not (Test-Path -LiteralPath $VenvPath)) {
    Write-Host "Creating .voice virtual environment..."
    & $Python -m venv $VenvPath
} else {
    Write-Host "Repairing .voice virtual environment..."
    & $Python -m venv --upgrade $VenvPath
}

$VenvPython = Join-Path $VenvPath "Scripts\python.exe"
if (-not (Test-Path -LiteralPath $VenvPython)) {
    throw "The virtual environment was not created or repaired correctly: $VenvPython"
}

Write-Host "Upgrading pip..."
& $VenvPython -m pip install --upgrade pip

Write-Host "Installing requirements..."
& $VenvPython -m pip install -r $RequirementsPath

Write-Host "Checking VoiceTest.py syntax..."
& $VenvPython -m py_compile (Join-Path $ProjectRoot "VoiceTest.py")

Write-Host ""
Write-Host "Ready."
Write-Host "Run with:"
Write-Host ".\.voice\Scripts\python.exe VoiceTest.py"
