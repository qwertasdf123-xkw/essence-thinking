@echo off
python -I -B "%~dp0sidebar.py" --choose --open
if errorlevel 1 pause
