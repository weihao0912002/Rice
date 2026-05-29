$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvPython = Join-Path $ProjectRoot ".voice\Scripts\python.exe"
$ScriptPath = Join-Path $ProjectRoot "VoiceTest.py"

if (-not (Test-Path -LiteralPath $VenvPython)) {
    throw ".voice virtual environment was not found. Run .\Setup-VoiceEnv.ps1 first."
}

& $VenvPython $ScriptPath
