@echo off
cd /d "%~dp0"
chcp 65001 >nul
"..\..\.floorplan-tools\python\python.exe" -X utf8 generate.py --cached --show
if errorlevel 1 pause
