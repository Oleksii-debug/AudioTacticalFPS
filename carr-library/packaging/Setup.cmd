@echo off
setlocal
chcp 65001 >nul
set "ORT_DISABLE_TELEMETRY=1"
set "HF_HUB_DISABLE_TELEMETRY=1"
set "HF_HUB_OFFLINE=1"
set "TRANSFORMERS_OFFLINE=1"
set "DO_NOT_TRACK=1"
cd /d "%~dp0"
if not exist "%~dp0runtime\python.exe" (
  echo Потрібен повний пакет Windows. Повністю розпакуйте пакет програми перед установленням.
  pause
  exit /b 1
)
"%~dp0runtime\python.exe" -I -B -X utf8 "%~dp0tools\native-setup\setup_local_native.py" --interactive --language uk %*
set "CARR_NATIVE_SETUP_EXIT=%ERRORLEVEL%"
if "%CARR_NATIVE_SETUP_EXIT%"=="3010" (
  pause
  exit /b 3010
)
if not "%CARR_NATIVE_SETUP_EXIT%"=="0" (
  pause
  exit /b %CARR_NATIVE_SETUP_EXIT%
)
call "%~dp0Install.cmd"
set "CARR_CORE_SETUP_EXIT=%ERRORLEVEL%"
if not "%CARR_CORE_SETUP_EXIT%"=="0" exit /b %CARR_CORE_SETUP_EXIT%
call "%~dp0SetupLocalAudio.cmd" --activate --language uk %*
exit /b %ERRORLEVEL%
