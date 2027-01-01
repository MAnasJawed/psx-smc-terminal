@echo off
title PSX SMC Pro Terminal
cd /d "%~dp0"

where python >nul 2>nul
if %errorlevel%==0 (
    python "%~dp0backend\server.py" --open
    goto :done
)

where py >nul 2>nul
if %errorlevel%==0 (
    py -3 "%~dp0backend\server.py" --open
    goto :done
)

echo.
echo [ERROR] Python 3 was not found on this laptop.
echo Please install Python 3 from https://www.python.org/downloads/
echo IMPORTANT: Check "Add Python to PATH" during installation.
echo.
pause
exit /b 1

:done
if %errorlevel% neq 0 pause
