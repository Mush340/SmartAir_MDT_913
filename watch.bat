@echo off
rem Double-click to watch every SmartAir MQTT message on the local broker.
rem Close the window or press Ctrl+C to stop watching.
echo Watching metrics, fan commands, alerts and status on localhost:1883 ...
echo.
docker exec -it smartair-mosquitto mosquitto_sub -v -t "metrics/#" -t "actuators/#" -t "alerts/#" -t "status/#"
pause
