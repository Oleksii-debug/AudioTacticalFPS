# Diagnostic only: this does not qualify or install the product.
# Reproduce the exact 8ffd WScript shortcut sequence before changing it.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new()
if ($PSVersionTable.PSVersion.Major -ne 5 -or ![Environment]::Is64BitProcess) {
    throw 'This probe requires the original 64-bit Windows PowerShell 5 host.'
}

function Plain($p) {
    $i = Get-Item -LiteralPath $p -Force
    if (($i.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw 'Use an ordinary local folder.'
    }
    return $i
}

function Parents($p) {
    $d = [IO.DirectoryInfo]::new([IO.Path]::GetFullPath($p))
    while ($null -ne $d) {
        $null = Plain $d.FullName
        $d = $d.Parent
    }
}

function Text-State([string]$value) {
    return [ordered]@{
        text = $value
        utf16_length = $value.Length
        utf16_hex = @($value.ToCharArray() | ForEach-Object { '{0:X4}' -f [int]$_ })
    }
}

function Link-State($link, [bool]$shellApplication = $false) {
    try {
        $path = if ($shellApplication) { [string]$link.Path } else { [string]$link.TargetPath }
        return [ordered]@{
            status = 'READ'
            target = Text-State $path
            working_directory = Text-State ([string]$link.WorkingDirectory)
            arguments = Text-State ([string]$link.Arguments)
        }
    } catch {
        return [ordered]@{ status = 'READ_ERROR'; error = $_.Exception.ToString() }
    }
}

function File-State([string]$path) {
    $item = Plain $path
    if ($item.PSIsContainer -or $item.Length -gt 65536) { throw 'Unexpected diagnostic file size or type.' }
    $bytes = [IO.File]::ReadAllBytes($path)
    return [ordered]@{
        path = Text-State $path
        bytes = $bytes.Length
        sha256 = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
        base64 = [Convert]::ToBase64String($bytes)
    }
}

function Release-Com($value) {
    if ($null -ne $value -and [Runtime.InteropServices.Marshal]::IsComObject($value)) {
        $null = [Runtime.InteropServices.Marshal]::FinalReleaseComObject($value)
    }
}

$root = [IO.Path]::GetFullPath($env:RESONANCE_SHORTCUT_ROOT)
$report = [IO.Path]::GetFullPath($env:RESONANCE_SHORTCUT_REPORT)
Parents $root
Parents ([IO.Path]::GetDirectoryName($report))
if (Test-Path -LiteralPath $report) { throw 'The diagnostic report already exists.' }
$programs = [Environment]::GetFolderPath([Environment+SpecialFolder]::Programs, [Environment+SpecialFolderOption]::Create)
if ([string]::IsNullOrWhiteSpace($programs)) { throw 'The per-user Start Menu is unavailable.' }
Parents $programs
$nonce = [Guid]::NewGuid().ToString('N')
$owned = New-Object 'System.Collections.Generic.List[object]'
$cases = New-Object 'System.Collections.Generic.List[object]'
$cleanup = New-Object 'System.Collections.Generic.List[object]'
$specs = @(
    @{ name = 'baseline'; instrumented = $false; same_directory = $false; unicode_target = $true; unicode_link = $true },
    @{ name = 'instrumented'; instrumented = $true; same_directory = $false; unicode_target = $true; unicode_link = $true },
    @{ name = 'same-directory-control'; instrumented = $false; same_directory = $true; unicode_target = $true; unicode_link = $true },
    @{ name = 'ascii-target-control'; instrumented = $false; same_directory = $false; unicode_target = $false; unicode_link = $true },
    @{ name = 'ascii-link-control'; instrumented = $false; same_directory = $false; unicode_target = $true; unicode_link = $false }
)

try {
    foreach ($spec in $specs) {
        $case = [ordered]@{ name = $spec.name; diagnostic_only = $true; original_guard = 'NOT_RUN'; states = [ordered]@{} }
        $shell = $null; $link = $null; $stageReader = $null; $opened = $null
        $freshShell = $null; $freshOpened = $null; $shellApplication = $null
        $folder = $null; $item = $null; $independent = $null
        try {
            $caseRoot = Join-Path $root ('case-' + $spec.name)
            if (Test-Path -LiteralPath $caseRoot) { throw 'Diagnostic case folder already exists.' }
            $null = New-Item -ItemType Directory -Path $caseRoot
            $caseTemp = Join-Path $caseRoot 'isolated-temp'
            $null = New-Item -ItemType Directory -Path $caseTemp
            $work = Join-Path $caseTemp ('resonance-setup-' + $nonce.Substring(0, 12))
            $null = New-Item -ItemType Directory -Path $work
            $targetName = if ($spec.unicode_target) { 'Resonance Owner Application Ω-start.cmd' } else { 'Resonance Owner Application ASCII-start.cmd' }
            $target = [IO.Path]::GetFullPath((Join-Path $caseRoot $targetName))
            $targetStream = [IO.File]::Open($target, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
            try {
                $dummyBytes = [Text.Encoding]::ASCII.GetBytes("@echo off`r`nexit /b 0`r`n")
                $targetStream.Write($dummyBytes, 0, $dummyBytes.Length)
            } finally { $targetStream.Dispose() }
            $hasher = [Security.Cryptography.SHA256]::Create()
            try { $expectedHash = [BitConverter]::ToString($hasher.ComputeHash($dummyBytes)).Replace('-', '').ToLowerInvariant() }
            finally { $hasher.Dispose() }
            if ((Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant() -cne $expectedHash) {
                throw 'Diagnostic target checksum mismatch.'
            }
            $working = [IO.Path]::GetDirectoryName($target)
            $case.expected = [ordered]@{ target = Text-State $target; working_directory = Text-State $working; arguments = Text-State ''; target_file = File-State $target }
            $label = if ($spec.unicode_link) { $env:RESONANCE_PROBE_LABEL } else { 'Resonance' }
            $shortcut = Join-Path $programs ($label + ' diagnostic ' + $nonce + ' ' + $spec.name + '.lnk')
            $stage = if ($spec.same_directory) { Join-Path $programs ('owner-start-menu-' + $nonce + '-' + $spec.name + '.lnk') } else { Join-Path $work 'owner-start-menu.lnk' }
            if ((Test-Path -LiteralPath $stage) -or (Test-Path -LiteralPath $shortcut)) { throw 'Diagnostic shortcut file already exists.' }
            $case.stage_path = Text-State $stage
            $case.final_path = Text-State $shortcut

            # Baseline and controls keep the production Save/release/Move/load
            # sequence without an intervening COM getter or stage reopen.
            # Only the separately named instrumented case adds those reads.
            $shell = New-Object -ComObject WScript.Shell
            $link = $shell.CreateShortcut($stage)
            $link.TargetPath = $target
            $link.WorkingDirectory = $working
            $link.Description = 'Резонанс / Resonance'
            if ($spec.instrumented) { $case.states.before_save = Link-State $link }
            $link.Save()
            $owned.Add(@{ path = $stage; created = (Plain $stage).CreationTimeUtc.Ticks })
            if ($spec.instrumented) {
                $case.states.after_save = Link-State $link
                $case.stage_after_save = File-State $stage
            }
            $null = [Runtime.InteropServices.Marshal]::FinalReleaseComObject($link)
            $link = $null
            $null = Plain $stage
            if ($spec.instrumented) {
                $stageReader = $shell.CreateShortcut($stage)
                $case.states.fresh_stage = Link-State $stageReader
                Release-Com $stageReader
                $stageReader = $null
                $case.stage_after_read = File-State $stage
            }
            [IO.File]::Move($stage, $shortcut)
            $owned.Add(@{ path = $shortcut; created = (Plain $shortcut).CreationTimeUtc.Ticks })
            $opened = $shell.CreateShortcut($shortcut)
            # Preserve the first getter values and the original -or short circuit.
            # No snapshot or independent reader runs before this comparison.
            $firstTarget = [string]$opened.TargetPath
            $case.states.first_target = Text-State $firstTarget
            $firstWorking = $null
            $workingReadForGuard = $false
            if ($firstTarget -ieq $target) {
                $firstWorking = [string]$opened.WorkingDirectory
                $workingReadForGuard = $true
            }
            try {
                if ($firstTarget -ine $target -or $firstWorking -ine $working) {
                    throw 'The Start Menu shortcut target differs.'
                }
                $case.original_guard = 'PASS'
            } catch {
                $case.original_guard = 'FAIL'
                $case.original_guard_error = $_.Exception.ToString()
            }
            if (!$workingReadForGuard) { $firstWorking = [string]$opened.WorkingDirectory }
            $case.states.first_final_guard = [ordered]@{
                target = Text-State $firstTarget
                working_directory = Text-State $firstWorking
                working_directory_read_for_guard = $workingReadForGuard
                note = 'WorkingDirectory is read after the guard only when the original -or short circuit skipped it.'
            }
            $case.states.final_same_shell_after_guard = Link-State $opened
            $case.final_after_guard = File-State $shortcut

            $freshShell = New-Object -ComObject WScript.Shell
            $freshOpened = $freshShell.CreateShortcut($shortcut)
            $case.states.final_fresh_shell = Link-State $freshOpened
            try {
                # Independent documented shell reader; never replaces the guard.
                $shellApplication = New-Object -ComObject Shell.Application
                $folder = $shellApplication.NameSpace($programs)
                if ($null -eq $folder) { throw 'Shell.Application could not open Programs.' }
                $item = $folder.ParseName([IO.Path]::GetFileName($shortcut))
                if ($null -eq $item) { throw 'Shell.Application could not find the exact shortcut name.' }
                $independent = $item.GetLink
                if ($null -eq $independent) { throw 'Shell.Application returned no link reader.' }
                $case.states.final_shell_application = Link-State $independent $true
            } catch {
                $case.states.final_shell_application = [ordered]@{ status = 'READ_ERROR'; error = $_.Exception.ToString() }
            }
            $case.final_after_readers = File-State $shortcut
            $case.target_bytes_unchanged = ((Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant() -ceq $expectedHash)
            $case.link_bytes_unchanged_by_later_readers = ($case.final_after_guard.sha256 -ceq $case.final_after_readers.sha256)
            if ($spec.instrumented) {
                $case.link_bytes_unchanged_by_move_and_reads = ($case.stage_after_save.sha256 -ceq $case.stage_after_read.sha256 -and $case.stage_after_save.sha256 -ceq $case.final_after_guard.sha256 -and $case.stage_after_save.sha256 -ceq $case.final_after_readers.sha256)
            }
            $case.diagnostic_execution = 'COMPLETE'
        } catch {
            $case.diagnostic_execution = 'ERROR'
            $case.error = $_.Exception.ToString()
        } finally {
            foreach ($com in @($independent, $item, $folder, $shellApplication, $freshOpened, $freshShell, $opened, $stageReader, $link, $shell)) {
                try { Release-Com $com } catch { $case.com_cleanup_error = $_.Exception.ToString() }
            }
            $cases.Add($case)
        }
    }
} finally {
    foreach ($entry in $owned) {
        if (Test-Path -LiteralPath $entry.path) {
            try {
                $file = Plain $entry.path
                if ($file.PSIsContainer -or $file.CreationTimeUtc.Ticks -ne $entry.created) { throw 'Owned shortcut identity changed; retained.' }
                Remove-Item -LiteralPath $entry.path -Force
                $cleanup.Add([ordered]@{ path = $entry.path; status = 'REMOVED_OWNED_FILE' })
            } catch {
                $cleanup.Add([ordered]@{ path = $entry.path; status = 'RETAINED'; error = $_.Exception.ToString() })
            }
        }
    }
    $result = [ordered]@{
        schema = 1
        status = 'DIAGNOSTIC_OBSERVATION'
        product_qualification = 'NOT_RUN'
        source_commit = $env:GITHUB_SHA
        workflow_run = $env:GITHUB_RUN_ID
        baseline_product_commit = '8ffd192175a9321fbc64fbde37c57c8de29f3dfa'
        baseline_template_blob = 'd71b73ec31cb3a7ea1f9afd73b2036668c6f46c6'
        powershell = $PSVersionTable.PSVersion.ToString()
        host_executable = (Get-Process -Id $PID).Path
        cmd_unicode_label = Text-State $env:RESONANCE_PROBE_LABEL
        programs = Text-State $programs
        script_sha256 = (Get-FileHash -LiteralPath $env:RESONANCE_SHORTCUT_PROBE -Algorithm SHA256).Hash.ToLowerInvariant()
        cases = @($cases.ToArray())
        cleanup = @($cleanup.ToArray())
    }
    $json = ($result | ConvertTo-Json -Depth 16) + [Environment]::NewLine
    $bytes = [Text.Encoding]::UTF8.GetBytes($json)
    if ($bytes.Length -gt 2097152) { throw 'Diagnostic report exceeded its bound.' }
    $stream = [IO.File]::Open($report, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    try { $stream.Write($bytes, 0, $bytes.Length) } finally { $stream.Dispose() }
    [Console]::WriteLine('RESONANCE_SHORTCUT_OBSERVATION_JSON_BEGIN')
    [Console]::Write($json)
    [Console]::WriteLine('RESONANCE_SHORTCUT_OBSERVATION_JSON_END')
}

foreach ($case in $cases) {
    Write-Host ($case.name + ': diagnostic=' + $case.diagnostic_execution + '; original guard=' + $case.original_guard)
}
Write-Host 'This report is diagnostic evidence only; no product qualification was performed.'
if ($cases.Count -ne 5 -or $cases[0].original_guard -ne 'PASS' -or @($cases | Where-Object { $_.diagnostic_execution -ne 'COMPLETE' }).Count -ne 0 -or @($cleanup | Where-Object { $_.status -eq 'RETAINED' }).Count -ne 0) {
    exit 1
}
exit 0
