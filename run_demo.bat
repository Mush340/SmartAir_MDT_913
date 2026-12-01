@echo off
rem Live demo: 200 classrooms in real time, starting mid-morning (09:20),
rem with 3 rooms that have a broken fan (listed at the top of the output).
cd /d "%~dp0"
py run_all.py --rooms 200 --speed 1 --start 09:20 --faults 3
pause
