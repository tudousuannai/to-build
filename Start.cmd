@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "SVPY=python.exe"
if exist "..\survey-solver\.venv\python.exe" set "SVPY=..\survey-solver\.venv\python.exe"
if exist ".venv\Scripts\python.exe" set "SVPY=.venv\Scripts\python.exe"
if exist ".venv\python.exe" set "SVPY=.venv\python.exe"
"%SVPY%" -X utf8 -c "import ezdxf" 2>nul
if errorlevel 1 (
  echo Python 3.10+ and ezdxf are required. See README.md.
  popd
  pause
  exit /b 1
)
"%SVPY%" -X utf8 -m survey_solver.quickstart
set "STATUS=%ERRORLEVEL%"
popd
if not "%~1"=="--batch" pause
exit /b %STATUS%
