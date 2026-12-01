@echo off
rem Double-click to start the SmartAir simulation with 200 classrooms (R001 to R200) at 5x speed.
rem Starts at 08:40, during the second lesson, so the school is already busy.
cd /d "%~dp0"
py run_all.py --rooms 200 --speed 5 --start 08:40
pause
