@echo off
rem Double-click to start the scan page; the browser opens on its own.
rem Closing this window stops the scanner page.
rem To skip the network search, put the printer's address after PRINTER=, e.g. set PRINTER=192.168.0.10
set PRINTER=

chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 scan.py %PRINTER% %*
) else (
    python scan.py %PRINTER% %*
)
if errorlevel 1 (
    echo.
    echo 스캐너가 멈췄습니다. 위의 메시지를 확인하세요.
    echo Python이 없다는 메시지라면 README의 "설치 1"대로 Python을 설치합니다.
    pause
)
