param(
    [string]$DestinationRoot = '',
    [switch]$NoLaunch,
    [switch]$PlanOnly
)

# Windows PowerShell 5.1. The distributable copy is saved as UTF-8 with BOM.
# This wrapper downloads build tools to one new private folder. The existing
# local-only assembler and sealed setup helper retain every admission gate.

function Read-BootstrapLock([string]$Path) {
    $lock = Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($lock.schema -ne 1 -or
        $lock.repository -cne 'https://github.com/Oleksii-debug/AudioTacticalFPS.git' -or
        $lock.source_commit -cnotmatch '^[0-9a-f]{40}$' -or
        $lock.python_source_lock_sha256 -cnotmatch '^[0-9a-f]{64}$') {
        throw 'Некоректний опис версії встановлення.'
    }
    foreach ($pin in @($lock.python, $lock.git)) {
        if ($pin.sha256 -cnotmatch '^[0-9a-f]{64}$' -or
            ([Uri]$pin.url).Scheme -cne 'https' -or
            ([Uri]$pin.url).Host -cne 'github.com') {
            throw 'В описі інструментів немає перевіреної HTTPS-адреси та контрольної суми.'
        }
    }
    if ($lock.git.bytes -ne 52686313) {
        throw 'Розмір зафіксованого інструмента Git не збігається.'
    }
    return $lock
}

function Get-VerifiedDownload($Pin, [string]$Destination, [int]$TimeoutSeconds = 1800) {
    if ($TimeoutSeconds -lt 1 -or $TimeoutSeconds -gt 1800) {
        throw 'Некоректний час очікування завантаження.'
    }
    if (Test-Path -LiteralPath $Destination) { throw 'Папка нового завантаження вже зайнята.' }
    $maximum = 512MB
    $size = $Pin.PSObject.Properties['bytes']
    if ($null -ne $size) { $maximum = [long]$size.Value }
    Add-Type -AssemblyName System.Net.Http
    $client = New-Object System.Net.Http.HttpClient
    $client.Timeout = [TimeSpan]::FromSeconds($TimeoutSeconds)
    $response = $null
    $inputStream = $null
    $outputStream = $null
    $partial = $Destination + '.part'
    $elapsed = [Diagnostics.Stopwatch]::StartNew()
    try {
        $response = $client.GetAsync([string]$Pin.url,
            [System.Net.Http.HttpCompletionOption]::ResponseHeadersRead).GetAwaiter().GetResult()
        $response.EnsureSuccessStatusCode() | Out-Null
        if ($response.RequestMessage.RequestUri.Scheme -cne 'https') {
            throw 'Завантаження перейшло на адресу без HTTPS.'
        }
        if ($response.Content.Headers.ContentLength -gt $maximum) {
            throw 'Завантаження перевищує розмір зафіксованого файла.'
        }
        $inputStream = $response.Content.ReadAsStreamAsync().GetAwaiter().GetResult()
        $outputStream = [IO.File]::Open($partial,
            [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write,
            [System.IO.FileShare]::None)
        $buffer = New-Object byte[] 1048576
        [long]$total = 0
        while ($true) {
            # ResponseHeadersRead stops HttpClient's timeout after headers.
            # Bound every content read as well as the complete acquisition.
            $remaining = (1000L * $TimeoutSeconds) - [long]$elapsed.ElapsedMilliseconds
            if ($remaining -le 0) { throw 'Перевищено час завантаження. Спробуйте ще раз.' }
            $read = $inputStream.ReadAsync($buffer, 0, $buffer.Length)
            if (-not $read.Wait([int][Math]::Min(60000, $remaining))) {
                throw 'Завантаження не відповідає. Перевірте інтернет і спробуйте ще раз.'
            }
            $count = $read.GetAwaiter().GetResult()
            if ($count -eq 0) { break }
            $total += $count
            if ($total -gt $maximum) { throw 'Завантаження перевищує дозволений розмір.' }
            $outputStream.Write($buffer, 0, $count)
        }
        $outputStream.Flush($true)
        $outputStream.Dispose()
        $outputStream = $null
        if (($null -ne $size -and $total -ne [long]$size.Value) -or
            (Get-FileHash -LiteralPath $partial -Algorithm SHA256).Hash.ToLowerInvariant() -cne $Pin.sha256) {
            throw 'Завантажений файл не відповідає контрольній сумі. Запуск зупинено.'
        }
        [IO.File]::Move($partial, $Destination)
    }
    finally {
        if ($null -ne $outputStream) { $outputStream.Dispose() }
        if ($null -ne $inputStream) { $inputStream.Dispose() }
        if ($null -ne $response) { $response.Dispose() }
        $client.Dispose()
    }
}

function Invoke-BootstrapProcess([string]$Executable, [string[]]$Arguments,
                                [string]$WorkingDirectory) {
    if (-not (Test-Path -LiteralPath $Executable -PathType Leaf)) {
        throw ('Потрібний локальний інструмент не знайдено: ' + $Executable)
    }
    $previous = $ErrorActionPreference
    $code = $null
    Push-Location -LiteralPath $WorkingDirectory
    try {
        # Git and pip print ordinary progress on stderr under Windows PowerShell.
        # Preserve that output, then decide success from the native exit code.
        $ErrorActionPreference = 'Continue'
        $global:LASTEXITCODE = $null
        & $Executable @Arguments 2>&1 | ForEach-Object { Write-Host $_ }
        $code = $global:LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previous
        Pop-Location
    }
    if ($null -eq $code -or $code -ne 0) {
        throw ('Крок не завершився успішно, код ' + $code + ': ' + $Executable)
    }
}

function Assert-InstallationReceipt([string]$Output, [string]$SourceCommit) {
    $receipt = Get-Content -LiteralPath (Join-Path $Output 'local-install-receipt.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $bundle = [IO.Path]::GetFullPath((Join-Path $Output 'bundle'))
    $launcher = [IO.Path]::GetFullPath([string]$receipt.launcher)
    $expectedLauncher = Join-Path $bundle 'ResearchLibrary.exe'
    if ($receipt.status -cne 'PASS' -or $receipt.installation -cne 'PASS' -or
        $receipt.audio -cne 'PASS' -or $receipt.process_cleanup -cne 'CONFIRMED' -or
        $receipt.source_commit -cne $SourceCommit -or
        [IO.Path]::GetFullPath([string]$receipt.bundle) -ine $bundle -or
        $launcher -ine $expectedLauncher -or -not (Test-Path -LiteralPath $launcher -PathType Leaf)) {
        throw 'Встановлення або аудіокомпонент не мають успішної перевірки. Автоматичного запуску не буде.'
    }
    return $launcher
}

function New-ResonanceShortcut([string]$Launcher, [string]$SourceCommit) {
    $desktop = [Environment]::GetFolderPath('DesktopDirectory')
    $name = 'Резонанс ' + $SourceCommit.Substring(0, 8)
    $path = Join-Path $desktop ($name + '.lnk')
    $number = 1
    while (Test-Path -LiteralPath $path) {
        $number += 1
        $path = Join-Path $desktop ($name + ' (' + $number + ').lnk')
    }
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($path)
    $shortcut.TargetPath = $Launcher
    $shortcut.WorkingDirectory = Split-Path -Parent $Launcher
    $shortcut.Description = 'Резонанс — локальна програма'
    $shortcut.Save()
    return $path
}

function Invoke-ResonanceBootstrap([string]$LockPath, [string]$DestinationRoot = '',
                                  [switch]$NoLaunch, [switch]$PlanOnly) {
    $ErrorActionPreference = 'Stop'
    $lock = Read-BootstrapLock $LockPath
    if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT -or
        -not [Environment]::Is64BitOperatingSystem -or [IntPtr]::Size -ne 8) {
        throw 'Запустіть цей файл у 64-бітній Windows 11.'
    }
    if ($env:GITHUB_ACTIONS -or $env:CI) {
        throw 'Локальне встановлення виконується на вашому ПК. Хмарний CI не є таким встановленням.'
    }
    if (-not $DestinationRoot) {
        $DestinationRoot = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Resonance\local-builds'
    }
    $DestinationRoot = [IO.Path]::GetFullPath($DestinationRoot)
    Write-Host 'Резонанс: підготовка програми на цьому компʼютері.'
    Write-Host ('Версія: ' + $lock.source_commit)
    Write-Host ('Нова папка буде створена в: ' + $DestinationRoot)
    Write-Host 'Потрібні інтернет та вільне місце для програми і локальних компонентів.'
    Write-Host 'Попередні встановлення, ваші документи та налаштування NVDA не змінюються.'
    if ($PlanOnly) { return }
    $taskName = $lock.source_commit.Substring(0, 12) + '-' + [Guid]::NewGuid().ToString('N').Substring(0, 12)
    $work = Join-Path $DestinationRoot $taskName
    New-Item -ItemType Directory -Path $DestinationRoot -Force | Out-Null
    New-Item -ItemType Directory -Path $work -ErrorAction Stop | Out-Null
    $transcript = Join-Path $work 'Встановлення.txt'
    $savedEnvironment = @{}
    $transcriptStarted = $false
    $installedLauncher = $null
    try {
        Start-Transcript -LiteralPath $transcript -ErrorAction Stop | Out-Null
        $transcriptStarted = $true
        $downloads = Join-Path $work 'downloads'
        $tools = Join-Path $work 'tools'
        $source = Join-Path $work 'source'
        $temporary = Join-Path $work 'temporary'
        foreach ($directory in @($downloads, $tools, $temporary)) {
            New-Item -ItemType Directory -Path $directory -ErrorAction Stop | Out-Null
        }
        $environment = @{
            PYTHONUTF8='1'; PYTHONDONTWRITEBYTECODE='1'; PYTHONUNBUFFERED='1'
            PIP_DISABLE_PIP_VERSION_CHECK='1'; PIP_CACHE_DIR=(Join-Path $work 'pip-cache')
            HF_HUB_DISABLE_IMPLICIT_TOKEN='1'; HF_HUB_DISABLE_TELEMETRY='1'
            HF_HOME=(Join-Path $work 'hf-cache'); DO_NOT_TRACK='1'
            GIT_CONFIG_NOSYSTEM='1'; GIT_CONFIG_GLOBAL=(Join-Path $work 'git-config')
            GIT_TERMINAL_PROMPT='0'; TEMP=$temporary; TMP=$temporary
        }
        foreach ($key in $environment.Keys) {
            $savedEnvironment[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
            [Environment]::SetEnvironmentVariable($key, $environment[$key], 'Process')
        }
        [IO.File]::WriteAllText($environment.GIT_CONFIG_GLOBAL, '')
        Write-Host '[1/7] Завантажую та перевіряю інструменти встановлення.'
        $gitArchive = Join-Path $downloads 'MinGit.zip'
        $pythonArchive = Join-Path $downloads 'python.tar.gz'
        Get-VerifiedDownload $lock.git $gitArchive
        Get-VerifiedDownload $lock.python $pythonArchive
        Write-Host '[2/7] Готую окремі інструменти в новій папці.'
        $gitDirectory = Join-Path $tools 'git'
        $pythonDirectory = Join-Path $tools 'python'
        Expand-Archive -LiteralPath $gitArchive -DestinationPath $gitDirectory -ErrorAction Stop
        New-Item -ItemType Directory -Path $pythonDirectory | Out-Null
        $tar = Join-Path $env:SystemRoot 'System32\tar.exe'
        # Windows tar cannot reliably accept Unicode argument paths. Keep the
        # archive and destination relative to the owned Unicode working directory.
        Invoke-BootstrapProcess $tar @('-xzf', 'downloads\python.tar.gz', '-C', 'tools\python') $work
        $git = Join-Path $gitDirectory 'cmd\git.exe'
        $python = Join-Path $pythonDirectory 'python\python.exe'
        if (-not (Test-Path -LiteralPath $git -PathType Leaf) -or
            -not (Test-Path -LiteralPath $python -PathType Leaf)) {
            throw 'У перевірених архівах немає потрібних локальних інструментів.'
        }
        $savedEnvironment['PATH'] = $env:PATH
        $env:PATH = (Split-Path -Parent $git) + ';' + $env:PATH
        Write-Host '[3/7] Отримую зафіксовану версію Резонансу.'
        Invoke-BootstrapProcess $git @('init', $source) $work
        Invoke-BootstrapProcess $git @('-C', $source, 'config', 'core.autocrlf', 'false') $work
        Invoke-BootstrapProcess $git @('-C', $source, 'remote', 'add', 'origin', $lock.repository) $work
        Invoke-BootstrapProcess $git @('-C', $source, 'fetch', '--depth=1', 'origin', $lock.source_commit) $work
        Invoke-BootstrapProcess $git @('-C', $source, 'checkout', '--detach', $lock.source_commit) $work
        Invoke-BootstrapProcess $git @('-C', $source, 'fsck', '--strict', '--no-reflogs') $work
        $product = Join-Path $source 'carr-library'
        $packaging = Join-Path $product 'packaging'
        if ((Get-FileHash -LiteralPath (Join-Path $packaging 'windows-python.json') -Algorithm SHA256).Hash.ToLowerInvariant() -cne $lock.python_source_lock_sha256) {
            throw 'Вибрана версія потребує іншого інструмента Python. Потрібен оновлений файл встановлення.'
        }
        Write-Host '[4/7] Готую локальне середовище. Це може тривати кілька хвилин.'
        $buildEnvironment = Join-Path $tools 'build-environment'
        Invoke-BootstrapProcess $python @('-I', '-B', '-X', 'utf8', '-m', 'venv', '--copies', $buildEnvironment) $work
        $builder = Join-Path $buildEnvironment 'Scripts\python.exe'
        foreach ($requirements in @('windows-sync-test-cp311.lock', 'windows-semantic-cp311.lock')) {
            Invoke-BootstrapProcess $builder @('-I', '-B', '-X', 'utf8', '-m', 'pip', '--isolated',
                '--disable-pip-version-check', '--cache-dir', $environment.PIP_CACHE_DIR, 'install',
                '--index-url', 'https://pypi.org/simple', '--only-binary=:all:', '--require-hashes',
                '-r', (Join-Path $packaging $requirements)) $work
        }
        $helper = Get-Content -LiteralPath (Join-Path $packaging 'local-install-helper.lock.json') -Raw -Encoding UTF8 | ConvertFrom-Json
        $helperPath = Join-Path $downloads $helper.helper_wheel.name
        Get-VerifiedDownload $helper.helper_wheel $helperPath
        Invoke-BootstrapProcess $builder @('-I', '-B', '-X', 'utf8', '-m', 'pip', '--isolated',
            '--disable-pip-version-check', 'install', '--no-index', '--no-deps', $helperPath) $work
        Write-Host '[5/7] Збираю програму для цього компʼютера.'
        $build = Join-Path $work 'build'
        Invoke-BootstrapProcess $builder @('-I', '-B', '-X', 'utf8',
            (Join-Path $packaging 'assemble_owner_delivery.py'), '--local-only',
            '--source-commit', $lock.source_commit, '--work', $build) $product
        $assembly = Get-Content -LiteralPath (Join-Path $build 'assembly.json') -Raw -Encoding UTF8 | ConvertFrom-Json
        $base = Join-Path $build 'local-only-base'
        if ($assembly.status -cne 'LOCAL_ONLY_ASSEMBLED_NOT_QUALIFIED' -or
            $assembly.distribution -cne 'PROHIBITED_LOCAL_ONLY' -or
            $assembly.source_commit -cne $lock.source_commit -or
            [IO.Path]::GetFullPath([string]$assembly.bundle) -ine [IO.Path]::GetFullPath($base)) {
            throw 'Локальна збірка не підтвердила потрібну версію.'
        }
        Write-Host '[6/7] Встановлюю програму та локальний аудіокомпонент.'
        $installation = Join-Path $work 'installation'
        Invoke-BootstrapProcess (Join-Path $base 'runtime\python.exe') @('-I', '-B', '-X', 'utf8',
            (Join-Path $base 'tools\install-setup\setup_local_install.py'), '--download',
            '--with-audio', '--output', $installation) $base
        $launcher = Assert-InstallationReceipt $installation $lock.source_commit
        $installedLauncher = $launcher
        Write-Host '[7/7] Встановлення завершено. Готую ярлик запуску.'
        Write-Host ('Програма: ' + $launcher)
        Write-Host ('Журнал: ' + $transcript)
        try {
            $shortcut = New-ResonanceShortcut $launcher $lock.source_commit
            Write-Host ('Ярлик на робочому столі: ' + $shortcut)
        }
        catch {
            Write-Host ('Не вдалося створити ярлик: ' + $_.Exception.Message)
            Write-Host ('Програма встановлена. Надалі відкривайте: ' + $launcher)
        }
        if (-not $NoLaunch) {
            Start-Process -FilePath $launcher -WorkingDirectory (Split-Path -Parent $launcher) | Out-Null
        }
        return $launcher
    }
    catch {
        if ($installedLauncher) {
            Write-Host ('Програму встановлено, але автоматичний запуск не вдався: ' + $_.Exception.Message)
            Write-Host ('Повторне встановлення не потрібне. Відкрийте: ' + $installedLauncher)
        }
        else {
            Write-Host ('Встановлення зупинено: ' + $_.Exception.Message)
            Write-Host 'Повторний запуск створить нову папку. Попередні встановлення не змінюються.'
        }
        Write-Host ('Журнал і завантажені файли збережені в: ' + $work)
        throw
    }
    finally {
        foreach ($key in $savedEnvironment.Keys) {
            [Environment]::SetEnvironmentVariable($key, $savedEnvironment[$key], 'Process')
        }
        if ($transcriptStarted) { Stop-Transcript | Out-Null }
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    try {
        [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
        $OutputEncoding = [Console]::OutputEncoding
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-ResonanceBootstrap -LockPath (Join-Path $PSScriptRoot 'bootstrap.lock.json') `
            -DestinationRoot $DestinationRoot -NoLaunch:$NoLaunch -PlanOnly:$PlanOnly | Out-Null
        exit 0
    }
    catch {
        Write-Host ('Помилка: ' + $_.Exception.Message)
        exit 1
    }
}
