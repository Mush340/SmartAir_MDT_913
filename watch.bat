@echo off
rem Double-click to watch every SmartAir MQTT message on the local broker.
rem Logs in over TLS as the read-only "monitor" account (password from .env).
rem Close the window or press Ctrl+C to stop watching.
cd /d "%~dp0"
set "MONITOR_PASS="
for /f "usebackq tokens=1,* delims==" %%a in (".env") do if "%%a"=="MONITOR_PASS" set "MONITOR_PASS=%%b"
if not defined MONITOR_PASS (
  echo MONITOR_PASS is missing from .env. Run:  py broker\setup_security.py
  pause
  exit /b 1
)
echo Watching metrics, fan commands, alerts and status on localhost:8883 (TLS) ...
echo.
docker exec -it smartair-mosquitto mosquitto_sub -h localhost -p 8883 --cafile /mosquitto/certs/ca.crt -u monitor -P "%MONITOR_PASS%" -v -t "metrics/#" -t "actuators/#" -t "alerts/#" -t "status/#"
pause
