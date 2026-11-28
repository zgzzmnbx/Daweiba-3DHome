@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 goto python
py -3 server.py --open %*
if errorlevel 1 pause
exit /b
:python
python server.py --open %*
if errorlevel 1 pause
