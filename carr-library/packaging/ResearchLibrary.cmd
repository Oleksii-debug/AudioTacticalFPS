@echo off
setlocal DisableDelayedExpansion
set "ORT_DISABLE_TELEMETRY=1"
set "HF_HUB_DISABLE_TELEMETRY=1"
set "HF_HUB_OFFLINE=1"
set "TRANSFORMERS_OFFLINE=1"
set "DO_NOT_TRACK=1"
set "CARR_PROGRAM_DIR=%~dp0"
if exist "%~dp0ocr\ocr-manifest.json" set "CARR_OCR_DIR=%~dp0ocr"
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Run Install.cmd in this folder first.
  pause
  exit /b 1
)
if not exist "%~dp0.venv\.installation-complete" (
  echo Installation is incomplete. Extract a fresh package into a new folder and run Install.cmd.
  pause
  exit /b 1
)
rem Model defaults belong to root options, not positional subcommands.
rem Keep the first command token and its payload unchanged for Python dispatch.
set "CARR_LAUNCH_FIRST=%~1"
if defined CARR_LAUNCH_FIRST if not "%CARR_LAUNCH_FIRST:~0,1%"=="-" goto launch_command
if not exist "%~dp0models\minilm-manifest.json" goto launch_command
"%~dp0.venv\Scripts\python.exe" -I -B -X utf8 -m carr_library --model-dir "%~dp0models\minilm" --model-manifest "%~dp0models\minilm-manifest.json" %*
goto launch_result
:launch_command
"%~dp0.venv\Scripts\python.exe" -I -B -X utf8 -m carr_library %*
:launch_result
if errorlevel 1 (
  echo The application could not start. The error is shown above.
  pause
  exit /b 1
)
