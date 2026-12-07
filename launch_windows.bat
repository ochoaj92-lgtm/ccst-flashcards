@echo off
setlocal
set "APP_DIR=%~dp0"
set "PYTHONPATH=%APP_DIR%;%PYTHONPATH%"

where pyw >nul 2>nul
if %ERRORLEVEL%==0 (
    start "" pyw -3 "%APP_DIR%ccst-flashcards.pyw" %*
    exit /b 0
)

where pythonw >nul 2>nul
if %ERRORLEVEL%==0 (
    start "" pythonw "%APP_DIR%ccst-flashcards.pyw" %*
    exit /b 0
)

where py >nul 2>nul
if %ERRORLEVEL%==0 (
    py -3 -m ccst_flashcards.cli %*
    exit /b %ERRORLEVEL%
)

where python >nul 2>nul
if %ERRORLEVEL%==0 (
    python -m ccst_flashcards.cli %*
    exit /b %ERRORLEVEL%
)

echo Python 3 was not found on PATH.
echo Install Python 3.10+ from https://www.python.org/downloads/ (check "Add Python to PATH").
pause
exit /b 1
