@echo off
rem Opens the SmartAir dashboards in your default browser, one tab each.
rem Docker Desktop and the full stack must be running first.

start "" "http://localhost:3000"
timeout /t 1 /nobreak >nul
start "" "http://localhost:1880/ui"
timeout /t 1 /nobreak >nul
start "" "http://localhost:1880"
timeout /t 1 /nobreak >nul
start "" "http://localhost:8086"
