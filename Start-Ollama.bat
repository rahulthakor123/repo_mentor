@echo off
title Repo Mentor - Ollama Tunnel
cd /d "%~dp0"
echo Starting Ollama, safe proxy, and tunnel for Repo Mentor...
echo Keep this window open while users are using the app. Press Ctrl+C to stop.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start_ollama_share.ps1"
if errorlevel 1 (
    echo.
    echo Something went wrong. Press any key to close...
    pause >nul
)
