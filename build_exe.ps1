# Build script for SKYPILOT AI Windows 11 executable
$ErrorActionPreference = "Stop"

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    throw "Virtual environment not found. Create it first: python -m venv .venv"
}

Write-Host "Ensuring PyInstaller is installed..." -ForegroundColor Cyan
& $venvPython -m pip install pyinstaller

Write-Host "Building SKYPILOT AI executable..." -ForegroundColor Cyan
& $venvPython -m PyInstaller skypilot.spec --noconfirm --clean

Write-Host "Build complete! Output: dist\SKYPILOT-AI\SKYPILOT-AI.exe" -ForegroundColor Green
