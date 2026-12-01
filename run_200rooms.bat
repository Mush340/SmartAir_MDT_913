@echo off
rem Double-click to start the SmartAir simulation with 200 classrooms (R001 to R200) at 20x speed.
cd /d "%~dp0"
py run_all.py --rooms 200 --speed 20
pause
