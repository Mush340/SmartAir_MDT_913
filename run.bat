@echo off
rem Double-click to start the SmartAir simulation (1 room, 20x speed).
rem Edit the line below to change the rooms or speed.
cd /d "%~dp0"
py run_all.py --rooms 1 --speed 20
pause
