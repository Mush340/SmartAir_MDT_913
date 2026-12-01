@echo off
rem Double-click to start the SmartAir simulation with one classroom (R001) at 20x speed.
cd /d "%~dp0"
py run_all.py --rooms 1 --speed 20
pause
