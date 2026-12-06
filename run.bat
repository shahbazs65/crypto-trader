@echo off
setlocal
cd /d "%~dp0"
set PY=python
where python >nul 2>nul || set PY=py
set S=skills

:menu
cls
echo ================================================
echo    CRYPTO TRADER SKILLS  (Binance / MEXC)
echo    Settings: trader\config.json
echo ================================================
echo   A. RUN EVERYTHING (autopilot: best trade idea)
echo   1. Setup check (internet + exchanges)
echo   2. Scanner      - setups dhoondo
echo   3. Funding      - crowded long/short? (scan)
echo   4. News         - watchlist coins ki news
echo   5. Entry check  - ek coin ka breakout
echo   6. Exit plan    - stop-loss aur target
echo   7. Time Machine - is trade ke chances
echo   8. Budget       - kitni quantity
echo   9. Risk check
echo  10. Tickets      - order ticket dekho
echo  11. Positions    - open trades aur P/L
echo  12. Trade log
echo  13. Alerts watch - alerts chalate raho
echo  14. Coin info
echo  15. My limits
echo   0. Exit
echo.
set /p C=Number likhein aur Enter: 

if /i "%C%"=="A" %PY% autopilot.py
if "%C%"=="1" %PY% check_setup.py
if "%C%"=="2" %PY% %S%\crypto-scanner\scan.py scan --watch 5
if "%C%"=="3" %PY% %S%\crypto-funding\funding.py scan
if "%C%"=="4" %PY% %S%\crypto-news\news.py
if "%C%"=="5" goto entry
if "%C%"=="6" goto exitplan
if "%C%"=="7" %PY% %S%\crypto-timemachine\timemachine.py run
if "%C%"=="8" %PY% %S%\crypto-budget\size.py plan
if "%C%"=="9" %PY% %S%\crypto-risk\check.py
if "%C%"=="10" %PY% %S%\crypto-broker\ticket.py show
if "%C%"=="11" %PY% %S%\crypto-broker\ticket.py positions
if "%C%"=="12" %PY% %S%\crypto-broker\ticket.py log
if "%C%"=="13" %PY% %S%\crypto-alerts\alerts.py watch
if "%C%"=="14" goto coin
if "%C%"=="15" %PY% %S%\crypto-risk\check.py limits
if "%C%"=="0" exit /b
echo.
pause
goto menu

:entry
set /p SYM=Coin (e.g. BTCUSDT): 
%PY% %S%\crypto-entry\entry.py check %SYM% --setup breakout --interval 15m
echo.
pause
goto menu

:exitplan
set /p SYM=Coin (e.g. BTCUSDT): 
set /p SIDE=long ya short: 
%PY% %S%\crypto-exit\exit.py plan %SYM% --side %SIDE% --stop atr:1.5 --target r:2
echo.
pause
goto menu

:coin
set /p SYM=Coin (e.g. SOL): 
%PY% %S%\crypto-coininfo\coininfo.py %SYM%
echo.
pause
goto menu
