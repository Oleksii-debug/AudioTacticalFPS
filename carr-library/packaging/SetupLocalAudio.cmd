@echo off
setlocal
chcp 65001 >nul
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Спочатку запустіть Install.cmd у цій папці. / First run Install.cmd in this folder.
  pause
  exit /b 1
)
if not exist "%~dp0.venv\.installation-complete" (
  echo Спочатку завершіть встановлення або відновлення. / First finish installation or Repair.
  pause
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -I -B -X utf8 "%~dp0tools\audio-setup\setup_local_audio.py" --interactive --activate --language uk %*
set "CARR_AUDIO_SETUP_EXIT=%ERRORLEVEL%"
if not "%CARR_AUDIO_SETUP_EXIT%"=="0" echo Підготовка аудіо не завершилася; подробиці вище. / Audio setup did not complete; see details above.
pause
exit /b %CARR_AUDIO_SETUP_EXIT%
