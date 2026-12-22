@echo off
python -IB -X utf8 "%~dp0server.py" --choose --open
if errorlevel 1 pause
