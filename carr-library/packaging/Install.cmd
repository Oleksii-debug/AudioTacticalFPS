@echo off
setlocal
set "ORT_DISABLE_TELEMETRY=1"
set "HF_HUB_DISABLE_TELEMETRY=1"
set "HF_HUB_OFFLINE=1"
set "TRANSFORMERS_OFFLINE=1"
set "DO_NOT_TRACK=1"
cd /d "%~dp0"
if exist "%~dp0runtime\python.exe" (
  "%~dp0runtime\python.exe" -I -B -X utf8 -c "import importlib.util,pathlib,runpy,sys; p=pathlib.Path(sys.argv[1]).absolute(); s=importlib.util.spec_from_file_location('trusted_setup_verifier',p/'install_windows.py'); v=importlib.util.module_from_spec(s); s.loader.exec_module(v); mr=v._read_metadata(p,p/'bundle-manifest.json',v.MAX_MANIFEST); m=v._manifest(p,mr); v.verify(p,manifest_bytes=mr); h=p/'tools/native-setup/setup_local_native.py'; b=v._read_metadata(p,h,1024*1024,expected=m['files']['tools/native-setup/setup_local_native.py']); a=sys.argv[2:]; sys.argv=[str(h),'--bundle',str(p),*(a if a else ['--interactive'])]; exec(compile(b,str(h),'exec'),{'__name__':'__main__','__file__':str(h)})" "%~dp0." %*
) else (
  py -3.11 -I -B -X utf8 "%~dp0install_windows.py"
)
if errorlevel 1 (
  echo Installation failed. The message above explains what needs attention.
  if /I not "%~1"=="--download" pause
  exit /b 1
)
if /I "%~1"=="--download" exit /b 0
echo Press any key to close this installer.
pause >nul
