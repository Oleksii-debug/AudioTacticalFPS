@echo off
setlocal
set "CARR_MUSICGEN_APP=%~dp0..\bundle"
if not exist "%CARR_MUSICGEN_APP%\.venv\Scripts\python.exe" (
  echo Place MusicGen-CPU next to the installed bundle folder created by SetupOnThisPC.cmd.
  echo Keep the installed bundle in its original location.
  pause
  exit /b 1
)
if not exist "%CARR_MUSICGEN_APP%\.venv\.installation-complete" (
  echo Finish SetupOnThisPC before setting up MusicGen.
  pause
  exit /b 1
)
"%CARR_MUSICGEN_APP%\.venv\Scripts\python.exe" -I -B -X utf8 "%~dp0tools\setup_musicgen_models.py" --companion "%~dp0." --interactive
set "CARR_MUSICGEN_EXIT=%ERRORLEVEL%"
if not "%CARR_MUSICGEN_EXIT%"=="0" echo MusicGen setup did not complete. The details are shown above.
pause
exit /b %CARR_MUSICGEN_EXIT%
