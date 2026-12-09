@echo off
setlocal
chcp 65001 >nul
set "RESONANCE_BOOTSTRAP_PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if exist "%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe" set "RESONANCE_BOOTSTRAP_PS=%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
"%RESONANCE_BOOTSTRAP_PS%" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0InstallResonanceOnThisPC.ps1"
set "RESONANCE_BOOTSTRAP_EXIT=%ERRORLEVEL%"
if not "%RESONANCE_BOOTSTRAP_EXIT%"=="0" echo Сталася помилка під час встановлення або запуску програми. Прочитайте повідомлення вище перед повторною спробою.
pause
exit /b %RESONANCE_BOOTSTRAP_EXIT%
