@echo off
setlocal
chcp 65001 >nul
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Run Install.cmd in this folder first.
  pause
  exit /b 1
)
if not exist "%~dp0.venv\.installation-complete" (
  echo Installation is incomplete. Finish the reviewed install or Repair first.
  pause
  exit /b 1
)
set "CARR_AUDIO_SETUP_OPTIONS=--activate --language uk"
if not "%~1"=="" set "CARR_AUDIO_SETUP_OPTIONS="
"%~dp0.venv\Scripts\python.exe" -I -B -X utf8 "%~dp0tools\audio-setup\setup_local_audio.py" --interactive %CARR_AUDIO_SETUP_OPTIONS% %*
set "CARR_AUDIO_SETUP_EXIT=%ERRORLEVEL%"
if not "%CARR_AUDIO_SETUP_EXIT%"=="0" echo Local audio setup did not complete. The details are shown above.
pause
exit /b %CARR_AUDIO_SETUP_EXIT%
