@echo off
setlocal
set "ORT_DISABLE_TELEMETRY=1"
set "HF_HUB_DISABLE_TELEMETRY=1"
set "HF_HUB_OFFLINE=1"
set "TRANSFORMERS_OFFLINE=1"
set "DO_NOT_TRACK=1"
if exist "%~dp0ocr\ocr-manifest.json" set "CARR_OCR_DIR=%~dp0ocr"
if exist "%~dp0runtime\python.exe" if exist "%~dp0tools\native-setup\setup_local_native.py" (
  "%~dp0runtime\python.exe" -I -B -X utf8 -c "import importlib.util,pathlib,runpy,sys; p=pathlib.Path(sys.argv[1]).absolute(); s=importlib.util.spec_from_file_location('trusted_setup_verifier',p/'install_windows.py'); v=importlib.util.module_from_spec(s); s.loader.exec_module(v); mr=v._read_metadata(p,p/'bundle-manifest.json',v.MAX_MANIFEST); m=v._manifest(p,mr); v.verify(p,manifest_bytes=mr); h=p/'tools/native-setup/setup_local_native.py'; b=v._read_metadata(p,h,1024*1024,expected=m['files']['tools/native-setup/setup_local_native.py']); sys.argv=[str(h),'--bundle',str(p),'--forward','check','--',*sys.argv[2:]]; exec(compile(b,str(h),'exec'),{'__name__':'__main__','__file__':str(h)})" "%~dp0." %*
  if errorlevel 1 (
    echo The local application could not start. Run Install.cmd or read the error above.
    pause
    exit /b 1
  )
  pause
  exit /b 0
)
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
"%~dp0.venv\Scripts\python.exe" -I -B -X utf8 -m carr_library.native_checks --bundle-root "%~dp0."
set "CHECK_RESULT=%ERRORLEVEL%"
if not "%CHECK_RESULT%"=="0" goto finished
"%~dp0.venv\Scripts\python.exe" -I -B -X utf8 -m carr_library --self-test
set "CHECK_RESULT=%ERRORLEVEL%"
:finished
pause
exit /b %CHECK_RESULT%
