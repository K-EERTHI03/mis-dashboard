@echo off
rem One-command entry point for Windows:
rem     run --input <folder> --output <folder>
rem It runs the misdash package that sits next to this script.

setlocal
rem %~dp0 is the folder this script is in. PYTHONPATH tells Python to look there.
set "PYTHONPATH=%~dp0;%PYTHONPATH%"

rem Prefer the "py" launcher (standard on Windows), else plain "python".
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -m misdash %*
) else (
    python -m misdash %*
)
exit /b %errorlevel%
