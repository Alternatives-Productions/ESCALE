@echo off
rem Build the Windows ESCALE folder (dist\ESCALE) - double-click, or add options:
rem   build.bat -Zip                  also make dist\ESCALE-<version>-win64.zip
rem   build.bat -Out C:\ESCALE        build somewhere else
rem See build.ps1 for everything it does.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build.ps1" %*
if errorlevel 1 (
    echo.
    echo BUILD FAILED - see the message above.
)
pause
