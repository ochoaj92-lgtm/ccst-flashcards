# Optional: Build a standalone Windows executable (.exe) using PyInstaller.
# Run in PowerShell on Windows: .\scripts\build_windows_exe.ps1
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

python -m pip install --upgrade pyinstaller
pyinstaller `
  --noconfirm `
  --onefile `
  --windowed `
  --name "CCST-Flashcards" `
  --add-data "ccst_flashcards\data\cards.json;ccst_flashcards\data" `
  ccst-flashcards.pyw

Write-Host "Built standalone executable: $Root\dist\CCST-Flashcards.exe"
