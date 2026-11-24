<#
  Builds File Conversion Tool (converter + PDF Editor + command-line tool):
    1. creates the virtual environment (first run only) and installs requirements
    2. draws the icons / installer artwork
    3. bundles the apps with PyInstaller         -> dist\FileConversionTool\
    4. smoke-tests the bundled command-line tool and the PDF Editor
    5. compiles the Windows installer with Inno   -> dist\installer\FileConversionTool-Setup-<version>.exe

  Usage:  powershell -ExecutionPolicy Bypass -File .\build.ps1 [-SkipInstaller]
#>
param([switch]$SkipInstaller)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $py)) {
    Write-Host "Creating virtual environment..." -ForegroundColor Cyan
    python -m venv .venv
    & $py -m pip install --upgrade pip
    & $py -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "Installing requirements failed" }
}

Write-Host "Drawing assets..." -ForegroundColor Cyan
& $py tools\make_assets.py
if ($LASTEXITCODE -ne 0) { throw "Asset generation failed" }

Write-Host "Running PyInstaller (this takes a few minutes)..." -ForegroundColor Cyan
& $py -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging\FileConversionTool.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

Write-Host "Smoke test..." -ForegroundColor Cyan
& dist\FileConversionTool\fct-cli.exe info
if ($LASTEXITCODE -ne 0) { throw "The bundled command-line tool does not start" }

Write-Host "Smoke test of the PDF Editor..." -ForegroundColor Cyan
$testRoot = Join-Path ([IO.Path]::GetTempPath()) "pdfeditor_build_test"
Remove-Item $testRoot -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Path $testRoot | Out-Null
$env:FCT_DATA_DIR = Join-Path $testRoot "appdata"      # keep the real settings / recent files untouched
$editorExe = "dist\FileConversionTool\PDFEditor.exe"

# 1. starts, opens a PDF and draws its window
$shot = Join-Path $testRoot "window.png"
$sample = Join-Path $PSScriptRoot "tests\samples\sample.pdf"
$editorArgs = @("--screenshot", $shot)
if (Test-Path $sample) { $editorArgs += $sample }
$env:FCT_SCREENSHOT_DELAY = "3500"
$proc = Start-Process -FilePath $editorExe -ArgumentList $editorArgs -PassThru
if (-not $proc.WaitForExit(90000)) { $proc.Kill(); throw "The bundled PDF Editor did not finish its start-up test" }
Remove-Item Env:\FCT_SCREENSHOT_DELAY
if (-not (Test-Path $shot)) { throw "The bundled PDF Editor did not start (no screenshot was produced)" }
Write-Host ("  started and drew its window ({0:N0} KB screenshot)" -f ((Get-Item $shot).Length / 1KB)) -ForegroundColor Green

# 2. edits, saves, prints and opens a Word file with the real code
$selftestDir = Join-Path $testRoot "selftest"
$proc = Start-Process -FilePath $editorExe -ArgumentList @("--selftest", $selftestDir) -PassThru
if (-not $proc.WaitForExit(300000)) { $proc.Kill(); throw "The bundled PDF Editor did not finish its self-test" }
$report = Join-Path $selftestDir "selftest.txt"
if (Test-Path $report) { Get-Content $report | ForEach-Object { Write-Host "  $_" } }
Remove-Item Env:\FCT_DATA_DIR
if ($proc.ExitCode -ne 0) { throw "The bundled PDF Editor failed its self-test" }
Remove-Item $testRoot -Recurse -Force -ErrorAction SilentlyContinue

if (-not $SkipInstaller) {
    $iscc = @(
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $iscc) { throw "Inno Setup 6 was not found. Install it with: winget install JRSoftware.InnoSetup" }
    Write-Host "Compiling installer..." -ForegroundColor Cyan
    & $iscc /Qp packaging\installer.iss
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
    Get-ChildItem dist\installer\*.exe | ForEach-Object { Write-Host ("Installer: {0} ({1:N0} MB)" -f $_.FullName, ($_.Length / 1MB)) -ForegroundColor Green }
}
