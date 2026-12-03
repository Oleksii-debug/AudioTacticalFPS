      - name: Install only GNU make in the existing MSYS2 build host
        id: msys2_make
        timeout-minutes: 8
        uses: msys2/setup-msys2@3c51bf698df1e37b2261f53cb67797b97761185c
        with:
          msystem: MSYS
          release: false
          update: false
          install: make
          cache: false
      - name: Record the actual MSYS2 make host before the unchanged MSVC build
        timeout-minutes: 2
        env:
          MUSICGEN_MSYS2_HOST: ${{ steps.msys2_make.outputs.msys2-location }}
        run: |
          $ErrorActionPreference = 'Stop'
          $root = [IO.Path]::GetFullPath($env:MUSICGEN_MSYS2_HOST)
          if ($root.TrimEnd('\') -ne 'C:\msys64') { throw 'The SDK requires the selected existing MSYS2 root.' }
          $files = @()
          foreach ($name in @('make.exe','bash.exe','cygpath.exe','pacman.exe','msys-2.0.dll')) {
            $path = Join-Path $root "usr\bin\$name"
            $item = Get-Item -LiteralPath $path -Force -ErrorAction Stop
            if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'A required build-host tool is not an ordinary file.' }
            $files += [ordered]@{path=$path;bytes=$item.Length;sha256=(Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()}
          }
          $make = Join-Path $root 'usr\bin\make.exe'
          $pacman = Join-Path $root 'usr\bin\pacman.exe'
          $version = @(& $make --version 2>&1)
          if ($LASTEXITCODE -ne 0 -or $version.Count -eq 0 -or [string]$version[0] -notmatch '^GNU Make [0-9]') { throw 'The selected GNU make did not execute.' }
          $package = @(& $pacman -Q make 2>&1)
          if ($LASTEXITCODE -ne 0 -or $package.Count -ne 1 -or [string]$package[0] -notmatch '^make \S+$') { throw 'The actual MSYS2 make package was not observed.' }
          $packageInfo = @(& $pacman -Qi make 2>&1)
          if ($LASTEXITCODE -ne 0) { throw 'The installed make package information is unavailable.' }
          $pacmanVersion = @(& $pacman --version 2>&1)
          if ($LASTEXITCODE -ne 0) { throw 'The selected package manager did not execute.' }
          $receipt = [ordered]@{
            schema='resonance.musicgen-build-host/1';status='HOST_TOOL_OBSERVED'
            action='msys2/setup-msys2@3c51bf698df1e37b2261f53cb67797b97761185c'
            root=$root;requested_packages=@('make');release=$false;update=$false;cache=$false
            package=([string]$package[0]);make_version=($version -join [Environment]::NewLine)
            package_info=($packageInfo -join [Environment]::NewLine);pacman_version=($pacmanVersion -join [Environment]::NewLine)
            files=$files;compiler_profile='UNCHANGED_MSVC_X64';native_sdk='NOT_RUN_AT_THIS_STAGE'
          }
          $json = $receipt | ConvertTo-Json -Depth 8
          if ($json.Length -gt 32768) { throw 'The build-host receipt exceeded its bound.' }
          $json | Set-Content 'musicgen-windows-results/msys2-build-host.json' -Encoding utf8
          Write-Output $json
