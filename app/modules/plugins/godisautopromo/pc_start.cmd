rem = r'''
@echo off
cls
setlocal
title godisAutoPromo PC-Helfer
set "HELPER=%LOCALAPPDATA%\godisAutoPromo"
set "PY="
echo.
echo   godisAutoPromo PC-Helfer wird eingerichtet ...
echo.
rem Python vom Soundalot-Agent (Autostart-Verknuepfung) zuerst, dann die ueblichen Orte
for /f "delims=" %%P in ('powershell -NoProfile -Command "$s=New-Object -ComObject WScript.Shell; Get-ChildItem ([Environment]::GetFolderPath('Startup')) -Filter *.lnk | ForEach-Object { $s.CreateShortcut($_.FullName).TargetPath } | Where-Object { $_ -match 'python' }" 2^>nul') do call :try "%%P"
for /f "delims=" %%P in ('dir /s /b "%LOCALAPPDATA%\GodIsChatALot-Desktop\python.exe" 2^>nul') do call :try "%%P"
for /f "delims=" %%P in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do call :try "%%P"
for /f "delims=" %%P in ('dir /s /b "%LOCALAPPDATA%\Programs\Python\python.exe" 2^>nul') do call :try "%%P"
for /f "delims=" %%P in ('where python 2^>nul') do call :try "%%P"
if not defined PY goto nopython
echo   Python gefunden: %PY%
if not exist "%HELPER%" mkdir "%HELPER%"
copy /y "%~f0" "%HELPER%\autopromo_helper.pyw" >nul || goto nocopy
start "" "%PY%" "%HELPER%\autopromo_helper.pyw" --setup
echo.
echo   Gestartet. Gleich kommt ein Fenster mit "Verbunden".
echo   Diese Datei in "Downloads" kannst du danach loeschen.
echo.
timeout /t 12 >nul
exit /b 0

:try
if defined PY exit /b 0
if not exist "%~dp1pythonw.exe" exit /b 0
"%~dp1python.exe" -c "import sys,ctypes,ssl;sys.exit(sys.version_info<(3,8))" >nul 2>&1
if errorlevel 1 exit /b 0
set "PY=%~dp1pythonw.exe"
exit /b 0

:nopython
echo   Auf diesem PC wurde kein Python gefunden.
echo.
echo   1. Seite python.org/downloads oeffnen und Python installieren.
echo   2. Diese Datei noch einmal doppelklicken.
echo.
pause
exit /b 1

:nocopy
echo   Der Helfer konnte nicht nach "%HELPER%" kopiert werden.
pause
exit /b 1
'''
