@echo off
rem One-click launcher: double-click this file to start Blip (nothing happens if
rem it's already running). Works from wherever the repo folder is. Uses Blip's own
rem Python (runtime\Blip.exe) when it's there, else an installed one.
cd /d "%~dp0"
if exist "%~dp0runtime\Blip.exe" (start "" "%~dp0runtime\Blip.exe" "%~dp0blip_control.pyw" start & exit /b 0)
where pyw >nul 2>nul && (start "" pyw "%~dp0blip_control.pyw" start & exit /b 0)
where pythonw >nul 2>nul && (start "" pythonw "%~dp0blip_control.pyw" start & exit /b 0)
echo Blip needs Python 3 for Windows: https://www.python.org/downloads/
echo Or download the Blip zip with its own Python from the Releases page.
pause
