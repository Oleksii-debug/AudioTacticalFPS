@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
set "RESONANCE_ONLINE_KIT=%~dp0"
set "RESONANCE_ONLINE_CORE="
set "RESONANCE_ONLINE_OUTPUT="
set "RESONANCE_ONLINE_REPORT="
set "RESONANCE_ONLINE_CONFIRM="
:arguments
if "%~1"=="" goto consent
if /I "%~1"=="--download" (
  set "RESONANCE_ONLINE_CONFIRM=1"
  shift
  goto arguments
)
if /I "%~1"=="--core-output" (
  if "%~2"=="" goto usage
  set "RESONANCE_ONLINE_CORE=%~2"
  shift
  shift
  goto arguments
)
if /I "%~1"=="--output" (
  if "%~2"=="" goto usage
  set "RESONANCE_ONLINE_OUTPUT=%~2"
  shift
  shift
  goto arguments
)
if /I "%~1"=="--report" (
  if "%~2"=="" goto usage
  set "RESONANCE_ONLINE_REPORT=%~2"
  shift
  shift
  goto arguments
)
goto usage
:consent
if defined RESONANCE_ONLINE_CONFIRM goto install
echo Resonance for Windows 11 x64
echo This installs the program for your account using exact verified downloads.
echo Internet access and approximately 4 GB of free space are needed.
echo Existing programs, libraries and settings are preserved.
echo Press Ctrl+C to cancel. No administrator access is required.
set "RESONANCE_ONLINE_ANSWER="
set /p "RESONANCE_ONLINE_ANSWER=Type YES to download and install; Enter cancels: "
setlocal EnableDelayedExpansion
if /I "!RESONANCE_ONLINE_ANSWER!"=="YES" (
  endlocal
  goto install
)
endlocal
exit /b 130
:install
rem Limit module lookup to this child process and the Windows PowerShell system modules.
set "PSModulePath=%SystemRoot%\System32\WindowsPowerShell\v1.0\Modules"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; $env:PSModulePath=[IO.Path]::Combine($PSHOME,'Modules'); function Hash($p){$hash=[Security.Cryptography.SHA256]::Create(); $stream=$null; try {$stream=[IO.File]::Open($p,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read); return [BitConverter]::ToString($hash.ComputeHash($stream)).Replace('-','').ToLowerInvariant()} finally {if($stream){$stream.Dispose()}; $hash.Dispose()}}; [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); function Plain($p){$d=Get-Item -LiteralPath $p -Force; if(!$d.PSIsContainer -or $d.FullName.StartsWith('\\')){throw 'Use a local directory.'}; while($d){if($d.Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'Redirected directories are not supported.'}; $d=$d.Parent}}; function Ensure($p){if(!(Test-Path -LiteralPath $p)){Ensure ([IO.Path]::GetDirectoryName($p)); [IO.Directory]::CreateDirectory($p)|Out-Null}; Plain $p}; $kit=[IO.Path]::GetFullPath($env:RESONANCE_ONLINE_KIT); Plain $kit; $helper=Join-Path $kit 'online_setup.py'; $h=Get-Item -LiteralPath $helper -Force; if($h.PSIsContainer -or ($h.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $h.Length -gt 67108864 -or (Hash $helper) -ne '@@SETUP_SHA@@'){throw 'Setup source checksum failed.'}; $tar=Join-Path $env:SystemRoot 'System32\tar.exe'; if(!(Test-Path -LiteralPath $tar -PathType Leaf)){throw 'Windows 11 tar.exe is required.'}; if(!$env:LOCALAPPDATA -or ![IO.Path]::IsPathRooted($env:LOCALAPPDATA)){throw 'LOCALAPPDATA is unavailable.'}; $base=Join-Path $env:LOCALAPPDATA 'Resonance\OnlineWork'; Ensure $base; $work=Join-Path $base ([Guid]::NewGuid().ToString('N')); $job=$null; $pythonDone=$true; try {New-Item -ItemType Directory -Path $work -ErrorAction Stop|Out-Null; Plain $work; $archive=Join-Path $work 'python.tar.gz'; Write-Host 'Downloading verified Python for this installation...'; $job=Start-Job -ScriptBlock {param($url,$path) $ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; $env:PSModulePath=[IO.Path]::Combine($PSHOME,'Modules'); [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $path -TimeoutSec 120} -ArgumentList '@@PYTHON_URL@@',$archive; $end=[DateTime]::UtcNow.AddSeconds(300); while($job.State -eq 'Running' -or $job.State -eq 'NotStarted'){if([DateTime]::UtcNow -gt $end){throw 'Python download exceeded its time limit.'}; if((Test-Path -LiteralPath $archive) -and (Get-Item -LiteralPath $archive).Length -gt @@PYTHON_SIZE@@){throw 'Python download exceeded its exact size.'}; Wait-Job -Job $job -Timeout 1|Out-Null}; Receive-Job -Job $job -ErrorAction Stop|Out-Null; if($job.State -ne 'Completed'){throw 'Python download did not complete.'}; Remove-Job -Job $job; $job=$null; if((Get-Item -LiteralPath $archive).Length -ne @@PYTHON_SIZE@@ -or (Hash $archive) -ne '@@PYTHON_SHA@@'){throw 'Python archive checksum failed.'}; & $tar '-xzf' $archive '-C' $work; if($LASTEXITCODE -ne 0){throw 'Python extraction failed.'}; $pyr=Join-Path $work 'python'; Plain $pyr; $python=Join-Path $pyr 'python.exe'; if((Hash $python) -ne '@@PYTHON_EXE_SHA@@'){throw 'Python executable checksum failed.'}; if((Hash $helper) -ne '@@SETUP_SHA@@'){throw 'Setup source changed.'}; $ownedHelper=Join-Path $work 'online_setup.py'; if(Test-Path -LiteralPath $ownedHelper){throw 'Private setup source already exists.'}; Copy-Item -LiteralPath $helper -Destination $ownedHelper; if((Hash $ownedHelper) -ne '@@SETUP_SHA@@'){throw 'Private setup source checksum failed.'}; $a=@('-I','-B','-S','-X','utf8',$ownedHelper,'--kit',$kit,'--work',$work,'--python-root',$pyr,'--download'); if($env:RESONANCE_ONLINE_CORE){$a+=@('--core-output',$env:RESONANCE_ONLINE_CORE)}; if($env:RESONANCE_ONLINE_OUTPUT){$a+=@('--output',$env:RESONANCE_ONLINE_OUTPUT)}; if($env:RESONANCE_ONLINE_REPORT){$a+=@('--report',$env:RESONANCE_ONLINE_REPORT)}; $pythonDone=$false; & $python @a; $code=$LASTEXITCODE; $pythonDone=$true; exit $code} catch {Write-Host ('Installation did not complete: '+$_.Exception.Message); exit 1} finally {if($job){Stop-Job -Job $job -ErrorAction SilentlyContinue; Remove-Job -Job $job -Force -ErrorAction SilentlyContinue}; if($pythonDone -and (Test-Path -LiteralPath $work)){Plain $work; Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue}}"
set "RESONANCE_SETUP_EXIT=%ERRORLEVEL%"
if not defined RESONANCE_ONLINE_CONFIRM pause
exit /b %RESONANCE_SETUP_EXIT%
:usage
echo Usage: Install.cmd [--download] [--core-output "NEW CORE FOLDER"] [--output "NEW PROGRAM FOLDER"] [--report "NEW REPORT FILE"]
exit /b 2
