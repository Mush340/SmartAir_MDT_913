@echo off
rem Double-click to start the SmartAir simulation with 200 classrooms (R001 to R200) at 5x speed.
rem Change --speed to 1 for real time (best for the live demo), or higher to move through the day faster.
cd /d "%~dp0"
py run_all.py --rooms 200 --speed 1 --start 07:25
pause
