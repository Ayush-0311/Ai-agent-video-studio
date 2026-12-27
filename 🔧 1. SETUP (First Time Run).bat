@echo off
setlocal
cd /d "%~dp0"
title SmartEdit - First Time Setup
echo This installs desktop dependencies, including missing Python and Node via winget.
echo Missing FFmpeg tools require a 114 MiB download. AI models use a separate confirmation in the app.
choice /C YN /M "Continue desktop setup"
if errorlevel 2 exit /b 1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup.ps1" -SkipModels
set "result=%ERRORLEVEL%"
pause
exit /b %result%
