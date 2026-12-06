@echo off
title Crypto Trader Dashboard
cd /d "%~dp0"
set PY=python
where python >nul 2>nul || set PY=py
echo Starting the Crypto Trader dashboard...
echo It opens in your browser at http://127.0.0.1:8765
echo Keep this window open while you use it. Close it to stop.
echo.
%PY% dashboard.py
pause
