# Owned VBCABLE Pack46 alternative for disposable hosted Windows acceptance.
# Dot-sourcing defines functions only. It never downloads, installs or changes trust.
# The unchanged Scream preparer remains the default. Every VBCABLE installation
# repeats ordinary kernel-policy catalog/member checks in the current run.
function Close-VbCableResources([object[]]$Resources, $Primary = $null) {
    $failures = [Collections.Generic.List[object]]::new()
    foreach ($resource in $Resources) {
        if ($null -ne $resource) {
            try { $resource.Dispose() } catch { $failures.Add($_) }
        }
    }
    if ($failures.Count -eq 0) { return }
    $notes = @($failures | ForEach-Object { $_.Exception.ToString() })
    if ($null -ne $Primary) {
        $previous = if ($Primary.Exception.Data.Contains('VBCABLE_RESOURCE_CLEANUP_ERRORS')) {
            @($Primary.Exception.Data['VBCABLE_RESOURCE_CLEANUP_ERRORS'])
        } else { @() }
        $Primary.Exception.Data['VBCABLE_RESOURCE_CLEANUP_ERRORS'] = @($previous + $notes)
        Write-Warning ('Owned prerequisite cleanup also failed: ' + ($notes -join '; '))
        return
    }
    $first = $failures[0]
    $first.Exception.Data['VBCABLE_RESOURCE_CLEANUP_ERRORS'] = $notes
    throw $first
}
function Get-VbCablePins {
    [ordered]@{
        'vbMmeCable64_win10.inf' = @(11361, 'cecf9181b6c85842d707330efc594824a749a1d9e01db46eba0e60e72f0a66ee')
        'vbaudio_cable64_win10.cat' = @(12993, '5d24c17858b49ad83bb856c66c24c5c2aecdb89cbaae2f8179c15d351124fa9f')
        'vbaudio_cable64_win10.sys' = @(144632, '7ebcbbe7004d185f7b29613cd27fdc2dd71c1712224b767a74d2f66bdc33a7ef')
        'vbaudio_cable64arm_win10.sys' = @(152824, '85c217af826c2e1d478b52afc7c2248889c8478030d44e8134bd4c23b8915216')
        'readme.txt' = @(3846, 'f865f3e78e37006d48e56c93f51eff4ca79acda9969854400d79bfa3db38a8d5')
    }
}
function Get-VbCableFile([string]$Path) {
    $item = Get-Item -LiteralPath $Path -Force
    if (-not ($item -is [IO.FileInfo]) -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'VBCABLE evidence must name an ordinary file.'
    }
    $parent = $item.Directory
    while ($null -ne $parent) {
        if ($parent.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'VBCABLE evidence cannot traverse a reparse directory.'
        }
        $parent = $parent.Parent
    }
    [ordered]@{ path = $item.FullName; bytes = $item.Length
        sha256 = (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash.ToLowerInvariant() }
}
function Assert-VbCableFile($File, [long]$Bytes, [string]$Sha256) {
    if ($File.bytes -ne $Bytes -or $File.sha256 -cne $Sha256) {
        throw 'Pinned VBCABLE package bytes changed.'
    }
}
function Receive-VbCableArchive([string]$Destination) {
    $url = 'https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip'
    $handler = [Net.Http.HttpClientHandler]::new()
    $handler.AllowAutoRedirect = $false
    $client = [Net.Http.HttpClient]::new($handler)
    $client.Timeout = [TimeSpan]::FromSeconds(60)
    $deadline = [Threading.CancellationTokenSource]::new([TimeSpan]::FromSeconds(90))
    $response = $null; $inputStream = $null; $outputStream = $null; $primary = $null
    try {
        $response = $client.GetAsync($url, [Net.Http.HttpCompletionOption]::ResponseHeadersRead, $deadline.Token).GetAwaiter().GetResult()
        if ([int]$response.StatusCode -ne 200 -or
            ($null -ne $response.Content.Headers.ContentLength -and $response.Content.Headers.ContentLength -ne 1324680)) {
            throw 'The pinned VBCABLE archive download status or size changed.'
        }
        $inputStream = $response.Content.ReadAsStreamAsync($deadline.Token).GetAwaiter().GetResult()
        $outputStream = [IO.FileStream]::new($Destination, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
        $buffer = [byte[]]::new(65536); [long]$total = 0
        while (($count = $inputStream.ReadAsync($buffer, 0, $buffer.Length, $deadline.Token).GetAwaiter().GetResult()) -ne 0) {
            $total += $count
            if ($total -gt 1324680) { throw 'VBCABLE archive exceeds its exact pinned size.' }
            $outputStream.Write($buffer, 0, $count)
        }
        $outputStream.Flush($true)
        $outputStream.Dispose(); $outputStream = $null
        $file = Get-VbCableFile $Destination
        Assert-VbCableFile $file 1324680 'bc44e8974191a5a2427d6c979e2dab08dbb09925f3f435dfa2f0ba3e45b6eb90'
        [ordered]@{ source = $url; file = $file }
    } catch { $primary = $_; throw }
    finally { Close-VbCableResources @($outputStream, $inputStream, $response, $client, $handler, $deadline) $primary }
}
function Expand-VbCableArchive([string]$Archive, [string]$Destination) {
    if (Test-Path -LiteralPath $Destination) { throw 'The owned VBCABLE package directory must be absent.' }
    $null = New-Item -ItemType Directory -Path $Destination
    $root = [IO.Path]::GetFullPath($Destination).TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
    $zip = [IO.Compression.ZipFile]::OpenRead($Archive)
    $primary = $null
    try {
        if ($zip.Entries.Count -lt 1 -or $zip.Entries.Count -gt 64) { throw 'Unexpected VBCABLE package entry count.' }
        [long]$expanded = 0; [long]$actualExpanded = 0
        $names = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
        foreach ($entry in $zip.Entries) {
            $relative = $entry.FullName.Replace('\', '/')
            $parts = $relative.TrimEnd('/').Split('/')
            if (-not $relative -or $relative.StartsWith('/') -or $relative.Contains(':') -or
                @($parts | Where-Object { $_ -in @('', '.', '..') -or
                    $_ -match '[<>:"|?*\x00-\x1f]' -or $_ -match '[. ]$' -or
                    $_ -match '^(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)' }).Count -ne 0 -or
                -not $names.Add($relative) -or (($entry.ExternalAttributes -shr 16) -band 61440) -eq 40960) {
                throw 'An archive member has an unsafe or ambiguous path.'
            }
            $expanded += $entry.Length
            if ($entry.Length -gt 16777216 -or $expanded -gt 33554432) { throw 'Expanded package exceeds its bound.' }
            $path = [IO.Path]::GetFullPath((Join-Path $Destination $relative))
            if (-not $path.StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) { throw 'An archive member escapes the owned directory.' }
            if ($relative.EndsWith('/')) {
                if ($entry.Length -ne 0) { throw 'An archive directory cannot contain bytes.' }
                $null = New-Item -ItemType Directory -Force -Path $path
            } else {
                $null = New-Item -ItemType Directory -Force -Path ([IO.Path]::GetDirectoryName($path))
                $inputStream = $null; $outputStream = $null; $memberFailure = $null
                try {
                    $inputStream = $entry.Open()
                    $outputStream = [IO.FileStream]::new($path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
                    $buffer = [byte[]]::new(65536); [long]$actualMember = 0
                    while (($count = $inputStream.Read($buffer, 0, $buffer.Length)) -ne 0) {
                        $actualMember += $count; $actualExpanded += $count
                        if ($actualMember -gt $entry.Length -or $actualMember -gt 16777216 -or $actualExpanded -gt 33554432) {
                            throw 'Actual expanded bytes exceed declared or absolute bounds.'
                        }
                        $outputStream.Write($buffer, 0, $count)
                    }
                    if ($actualMember -ne $entry.Length) { throw 'Actual archive member size differs from its declaration.' }
                    $outputStream.Flush($true)
                } catch { $memberFailure = $_; throw }
                finally { Close-VbCableResources @($outputStream, $inputStream) $memberFailure }
            }
        }
    } catch { $primary = $_; throw }
    finally { Close-VbCableResources @($zip) $primary }
    $files = @(Get-ChildItem -LiteralPath $Destination -File -Recurse | Sort-Object FullName)
    if ($files.Count -ne 31) { throw 'The pinned full VBCABLE package inventory changed.' }
    @($files | ForEach-Object {
        $file = Get-VbCableFile $_.FullName
        [ordered]@{ name = [IO.Path]::GetRelativePath($Destination, $_.FullName)
            bytes = $file.bytes; sha256 = $file.sha256 }
    })
}
function Get-VbCableVerificationPlan([string]$InfText) {
    # Check the real pinned INF declaration, including ARM64 SourceDisksFiles
    # retained beside x64. No stale inspection receipt can authorize installation.
    $section = ''; $members = @()
    foreach ($raw in ($InfText -split '\r?\n')) {
        $line = ($raw -split ';', 2)[0].Trim()
        if ($line -match '^\[([^\]]+)\]$') { $section = $Matches[1]; continue }
        if ($section -ceq 'SourceDisksFiles' -and $line) {
            if ($line -notmatch '^([A-Za-z0-9_]+\.sys)\s*=\s*222$') { throw 'Unexpected INF source declaration.' }
            $members += $Matches[1]
        }
    }
    $expected = @('vbaudio_cable64_win10.sys', 'vbaudio_cable64arm_win10.sys')
    if ($members.Count -ne 2 -or ($members -join '|') -cne ($expected -join '|')) {
        throw 'The VBCABLE INF source closure changed or is incomplete.'
    }
    @(
        [ordered]@{ file = 'vbaudio_cable64_win10.cat'; catalog = $null }
        [ordered]@{ file = 'vbMmeCable64_win10.inf'; catalog = 'vbaudio_cable64_win10.cat' }
        foreach ($member in $members) {
            [ordered]@{ file = $member; catalog = 'vbaudio_cable64_win10.cat' }
        }
    )
}
function Set-VbCableOwnerState([string]$RequestPath, [string]$Status, [string]$Reason) {
    $marker = Join-Path $work 'vbcable-cleanup-pending.json'
    $value = [ordered]@{
        schema = 1; status = $Status; source_commit = $env:GITHUB_SHA
        run_id = $env:GITHUB_RUN_ID; run_attempt = $env:GITHUB_RUN_ATTEMPT
        work_directory = $work; request = (Get-VbCableFile $RequestPath); reason = $Reason
    }
    $temporary = $marker + '.' + [Guid]::NewGuid().ToString('N')
    try {
        [IO.File]::WriteAllText($temporary, (ConvertTo-Json -InputObject $value -Depth 5), [Text.UTF8Encoding]::new($false))
        [IO.File]::Move($temporary, $marker, $true)
    } finally {
        if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary }
    }
}
function Get-VbCableSettlement([string]$ResponsePath, [string]$RequestPath, [string]$Bridge) {
    $file = Get-VbCableFile $ResponsePath
    if ($file.bytes -gt 65536) { throw 'The owned prerequisite bridge receipt exceeds its bound.' }
    $response = [IO.File]::ReadAllText($ResponsePath) | ConvertFrom-Json
    if ($response.schema -ne 1 -or $response.kind -cne 'carr-owned-prerequisite-command' -or
        $response.status -cnotin @('COMPLETE', 'FAIL') -or $response.source_commit -cne $env:GITHUB_SHA -or
        $response.request_sha256 -cne (Get-VbCableFile $RequestPath).sha256 -or
        $response.script_sha256 -cne (Get-VbCableFile $Bridge).sha256 -or
        ($response.owned_family_cleanup -cne 'SETTLED' -and
            -not ($response.status -ceq 'FAIL' -and $response.owned_family_cleanup -ceq 'NOT_STARTED'))) {
        throw 'The current-source bridge has not witnessed its exact command family settling.'
    }
    [pscustomobject]@{ Response = $response; File = $file }
}
function Wait-VbCableSettlement($Child, [string]$ResponsePath, [string]$RequestPath,
                                [string]$Bridge, [double]$DiagnosticSeconds) {
    if (-not [double]::IsFinite($DiagnosticSeconds) -or $DiagnosticSeconds -le 0 -or $DiagnosticSeconds -gt 90) {
        throw 'Invalid owned prerequisite diagnostic deadline.'
    }
    $watch = [Diagnostics.Stopwatch]::StartNew()
    $firstFailure = $null; $pendingRecorded = $false
    while ($true) {
        $exited = $false
        try { $exited = $Child.WaitForExit(100) }
        catch { if ($null -eq $firstFailure) { $firstFailure = $_ } }
        if ($watch.Elapsed.TotalSeconds -ge $DiagnosticSeconds -and $null -eq $firstFailure) {
            try { throw [TimeoutException]::new('The owned prerequisite exceeded its diagnostic deadline; its native cleanup is retained.') }
            catch { $firstFailure = $_ }
        }
        if ($exited) {
            $settlement = $null
            try { $settlement = Get-VbCableSettlement $ResponsePath $RequestPath $Bridge }
            catch { if ($null -eq $firstFailure) { $firstFailure = $_ } }
            if ($null -ne $settlement) {
                if ($pendingRecorded) {
                    # Failure remains failure after a late settlement. This
                    # marker allows later exact cleanup only after the witness.
                    try { Set-VbCableOwnerState $RequestPath 'SETTLED' $firstFailure.Exception.Message }
                    catch {
                        $firstFailure.Exception.Data['VBCABLE_MARKER_UPDATE_ERROR'] = $_.Exception.ToString()
                        Write-Warning ('Retained-owner marker update also failed: ' + $_.Exception.Message)
                    }
                }
                return [pscustomobject]@{ Settlement = $settlement; Failure = $firstFailure }
            }
        }
        if ($null -ne $firstFailure -and -not $pendingRecorded) {
            Write-Warning ('Retaining the bridge and prerequisite file locks until exact native settlement: ' + $firstFailure.Exception.Message)
            try {
                Set-VbCableOwnerState $RequestPath 'PENDING' $firstFailure.Exception.Message
                $pendingRecorded = $true
            } catch {
                # A failure to record a marker cannot release the live owner.
                Write-Warning ('The retained-owner marker could not be saved: ' + $_.Exception.Message)
            }
        }
        # The shared command budget is the operation timeout. A retained cleanup
        # may outlive it, exactly as AudioCleanupPending requires. Never kill the
        # bridge or infer family completion from its PID exit. The disposable CI
        # job bound may end this failed scenario without a settlement claim.
        if ($exited) { Start-Sleep -Milliseconds 100 }
    }
}
function Invoke-VbCableProcess([string]$Executable, [string[]]$Arguments, [string]$LogPath, [int]$Seconds = 30) {
    if ($Seconds -lt 1 -or $Seconds -gt 60) { throw 'Unexpected owned command deadline.' }
    $python = [IO.Path]::GetFullPath($PythonExecutable)
    $runner = [IO.Path]::GetFullPath($env:RUNNER_TEMP).TrimEnd('\') + '\'
    if (-not $python.StartsWith($runner, [StringComparison]::OrdinalIgnoreCase) -or
        -not (Test-Path -LiteralPath $python -PathType Leaf)) {
        throw 'The prerequisite command requires the already prepared Python inside RUNNER_TEMP.'
    }
    $bridge = Join-Path $PSScriptRoot 'windows_prerequisite_command.py'
    $requestPath = $LogPath + '.request.json'
    $responsePath = $LogPath + '.process.json'
    if ((Test-Path -LiteralPath $requestPath) -or (Test-Path -LiteralPath $responsePath)) {
        throw 'Owned prerequisite command files must be absent.'
    }
    $request = [ordered]@{
        schema = 1; source_commit = $env:GITHUB_SHA; executable = $Executable
        arguments = @($Arguments); work_directory = $work
        log_path = $LogPath; timeout = $Seconds
    }
    [IO.File]::WriteAllText($requestPath, (ConvertTo-Json -InputObject $request -Depth 5), [Text.UTF8Encoding]::new($false))
    $start = [Diagnostics.ProcessStartInfo]::new()
    $start.FileName = $python; $start.UseShellExecute = $false
    # No redirected pipes here. The bridge owns the native family and captures
    # its counted pipes into regular evidence files before returning.
    foreach ($argument in @('-I', '-B', '-X', 'utf8', $bridge, '--request', $requestPath, '--receipt', $responsePath)) {
        $start.ArgumentList.Add($argument)
    }
    $child = [Diagnostics.Process]::new(); $child.StartInfo = $start
    $started = $false; $settled = $false; $primary = $null
    try {
        if (-not $child.Start()) { throw 'The owned prerequisite bridge did not start.' }
        $started = $true
        $completion = Wait-VbCableSettlement $child $responsePath $requestPath $bridge ($Seconds + 15)
        $settled = $true
        $response = $completion.Settlement.Response
        $responseFile = $completion.Settlement.File
        if ($null -ne $completion.Failure) { throw $completion.Failure }
        if ($child.ExitCode -ne 0 -or $response.status -cne 'COMPLETE') {
            $detail = if ($null -ne $response.PSObject.Properties['error']) { [string]$response.error } else { 'No successful bridge exit.' }
            throw ('The owned prerequisite command failed after confirmed settlement: ' + $detail)
        }
        foreach ($entry in @($response.stdout, $response.stderr)) {
            $actual = Get-VbCableFile $entry.path
            if ($actual.bytes -gt 1048576 -or $actual.bytes -ne $entry.bytes -or $actual.sha256 -cne $entry.sha256) {
                throw 'Owned native command output changed after bounded collection.'
            }
        }
        if ($response.stdout.path -cne $LogPath -or $response.stderr.path -cne ($LogPath + '.stderr')) {
            throw 'The bridge returned output outside its exact owned logs.'
        }
        [ordered]@{ exit_code = $response.exit_code; stdout = $response.stdout; stderr = $response.stderr
            owner = [ordered]@{ source_commit = $response.source_commit; script_sha256 = $response.script_sha256
                source_files = @($response.source_files); request = (Get-VbCableFile $requestPath)
                receipt = $responseFile; owned_family_cleanup = $response.owned_family_cleanup } }
    } catch { $primary = $_; throw }
    finally {
        if ($started -and -not $settled) {
            # An unexpected parent-side exception also retains the exact owner.
            # This cannot unwind the caller's locked tool/member scope early.
            $completion = Wait-VbCableSettlement $child $responsePath $requestPath $bridge ($Seconds + 15)
            $settled = $true
            if ($null -eq $primary -and $null -ne $completion.Failure) { $primary = $completion.Failure }
        }
        Close-VbCableResources @($child) $primary
    }
}
function Open-VbCableSignTool {
    $root = Join-Path ([Environment]::GetEnvironmentVariable('ProgramFiles(x86)')) 'Windows Kits\10\bin'
    $versions = @(Get-ChildItem -LiteralPath $root -Directory |
        Where-Object { $_.Name -cmatch '^10\.0\.\d+\.\d+$' -and -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) } |
        Sort-Object { [version]$_.Name } -Descending)
    if ($versions.Count -gt 64) { throw 'Unexpected installed Windows SDK inventory.' }
    $path = $null
    foreach ($version in $versions) {
        $candidate = Join-Path $version.FullName 'x64\signtool.exe'
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { $path = $candidate; break }
    }
    if ($null -eq $path) { throw 'An installed x64 Microsoft SDK SignTool is required.' }
    $stream = [IO.File]::Open($path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try {
        $file = Get-VbCableFile $path
        if ($file.bytes -lt 64 -or $file.bytes -gt 16777216) { throw 'Unexpected SignTool executable size.' }
        $reader = [IO.BinaryReader]::new($stream, [Text.Encoding]::UTF8, $true)
        try {
            if ($reader.ReadUInt16() -ne 0x5a4d) { throw 'SignTool is not a PE executable.' }
            $stream.Position = 0x3c; $offset = $reader.ReadInt32()
            if ($offset -lt 64 -or $offset -gt $stream.Length - 6) { throw 'Invalid SignTool PE header.' }
            $stream.Position = $offset
            if ($reader.ReadUInt32() -ne 0x4550 -or $reader.ReadUInt16() -ne 0x8664) { throw 'SignTool must be x64.' }
        } finally { $reader.Dispose() }
        $signature = Get-AuthenticodeSignature -LiteralPath $path
        if ($signature.Status -ne [System.Management.Automation.SignatureStatus]::Valid -or $null -eq $signature.SignerCertificate) {
            throw 'Ordinary Windows signature validation rejected installed SignTool.'
        }
        $certificate = $signature.SignerCertificate
        $organization = Get-DevConSignerOrganization $certificate.SubjectName
        $version = [Diagnostics.FileVersionInfo]::GetVersionInfo($path)
        if ($version.OriginalFilename -ine 'signtool.exe' -or
            [string]::IsNullOrWhiteSpace($version.FileVersion) -or [string]::IsNullOrWhiteSpace($version.ProductVersion)) {
            throw 'The installed signed executable does not identify itself as versioned SignTool.'
        }
        $observation = [ordered]@{
            path = $file.path; bytes = $file.bytes; sha256 = $file.sha256
            machine = 'x64'; original_filename = $version.OriginalFilename
            file_version = $version.FileVersion; product_version = $version.ProductVersion
            signature = [ordered]@{ status = [string]$signature.Status
                signature_type = [string]$signature.SignatureType; organization = $organization
                subject = $certificate.Subject; issuer = $certificate.Issuer; thumbprint = $certificate.Thumbprint }
        }
        [pscustomobject]@{ Stream = $stream; Observation = $observation }
    } catch {
        $primary = $_
        Close-VbCableResources @($stream) $primary
        throw
    }
}
function Get-VbCableInventory {
    $devices = @(Get-CimInstance Win32_PnPEntity)
    $packages = @(Get-WindowsDriver -Online)
    if ($devices.Count -gt 4096 -or $packages.Count -gt 4096) { throw 'Unexpected native driver inventory size.' }
    $matchingDevices = @($devices | Where-Object {
        $_.Service -ceq 'VBAudioVACMME' -or @($_.HardwareID | Where-Object { $_ -ceq 'VBAudioVACWDM' }).Count -ne 0
    })
    $matchingPackages = @($packages | Where-Object {
        [IO.Path]::GetFileName($_.OriginalFileName) -ieq 'vbMmeCable64_win10.inf'
    })
    [ordered]@{
        devices = $matchingDevices; packages = $matchingPackages
        all_device_ids = @($devices | ForEach-Object { [string]$_.PNPDeviceID } | Sort-Object)
        service_present = (Test-Path -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Services\VBAudioVACMME')
    }
}
function Assert-VbCableAbsent($Inventory) {
    if ($Inventory.service_present -or @($Inventory.devices).Count -ne 0 -or @($Inventory.packages).Count -ne 0) {
        throw 'A VBCABLE device, service or package already exists; no existing installation will be changed.'
    }
}
function Get-VbCableDeviceProperty([string]$DeviceId, [string]$Key) {
    $properties = @(Get-PnpDeviceProperty -InstanceId $DeviceId -KeyName $Key)
    if ($properties.Count -ne 1 -or $properties[0].InstanceId -cne $DeviceId -or $properties[0].KeyName -cne $Key) {
        throw 'The native device property is missing or ambiguous.'
    }
    $properties[0].Data
}
function Resolve-VbCableImage([string]$RawPath, [string]$SystemRoot) {
    if ([string]::IsNullOrWhiteSpace($RawPath) -or $RawPath.IndexOf([char]0) -ge 0) { throw 'The kernel service image path is absent.' }
    $path = $RawPath
    if ($path.StartsWith('"') -and $path.EndsWith('"')) { $path = $path.Substring(1, $path.Length - 2) }
    if ($path.Contains('"')) { throw 'The kernel service image path has unexpected arguments.' }
    if ($path.StartsWith('\??\', [StringComparison]::Ordinal)) { $path = $path.Substring(4) }
    if ($path.StartsWith('\SystemRoot\', [StringComparison]::OrdinalIgnoreCase)) {
        $path = Join-Path $SystemRoot $path.Substring(12)
    } elseif ($path.StartsWith('%SystemRoot%\', [StringComparison]::OrdinalIgnoreCase)) {
        $path = Join-Path $SystemRoot $path.Substring(13)
    } elseif ($path.StartsWith('System32\', [StringComparison]::OrdinalIgnoreCase)) {
        $path = Join-Path $SystemRoot $path
    }
    if ($path -notmatch '^[A-Za-z]:\\' -or $path -match '(^|\\)\.\.?($|\\)') { throw 'The kernel image must be a local absolute path.' }
    $full = [IO.Path]::GetFullPath($path)
    $driverRoot = [IO.Path]::GetFullPath((Join-Path $SystemRoot 'System32\DriverStore\FileRepository')).TrimEnd('\') + '\'
    if (-not $full.StartsWith($driverRoot, [StringComparison]::OrdinalIgnoreCase) -or
        [IO.Path]::GetFileName($full) -ine 'vbaudio_cable64_win10.sys' -or
        [IO.Path]::GetFileName([IO.Path]::GetDirectoryName($full)) -notmatch '^vbmmecable64_win10\.inf_amd64_[0-9a-f]{16}$' -or
        [IO.Path]::GetDirectoryName([IO.Path]::GetDirectoryName($full)).TrimEnd('\') -ine $driverRoot.TrimEnd('\')) {
        throw 'The kernel image is not the exact x64 DIRID13 package image.'
    }
    $full
}
function Get-VbCablePackageEvidence([string]$PublishedInf) {
    if ($PublishedInf -cnotmatch '^oem[0-9]{1,4}\.inf$') { throw 'An exact published OEM INF is required.' }
    $packages = @(Get-WindowsDriver -Online | Where-Object { $_.Driver -ceq $PublishedInf })
    if ($packages.Count -ne 1 -or $packages[0].ProviderName -cne 'VB-Audio Software' -or
        $packages[0].ClassName -ine 'MEDIA' -or [string]$packages[0].Version -cne '3.5.2.0' -or $packages[0].Inbox) {
        throw 'The observed driver store package differs from the pinned VBCABLE identity.'
    }
    $original = [IO.Path]::GetFullPath($packages[0].OriginalFileName)
    $directory = [IO.Path]::GetDirectoryName($original)
    if ([IO.Path]::GetFileName($original) -ine 'vbMmeCable64_win10.inf') { throw 'Unexpected driver store INF.' }
    $null = Resolve-VbCableImage (Join-Path $directory 'vbaudio_cable64_win10.sys') $env:SystemRoot
    $pins = Get-VbCablePins
    $files = @()
    # This observed DIRID13 directory is explicitly amd64. Its installed file
    # set differs from the full staging package, whose ARM64 member still
    # receives its mandatory ordinary kernel-policy check before installation.
    foreach ($name in @('vbMmeCable64_win10.inf', 'vbaudio_cable64_win10.cat', 'vbaudio_cable64_win10.sys')) {
        $entry = Get-VbCableFile (Join-Path $directory $name)
        Assert-VbCableFile $entry $pins[$name][0] $pins[$name][1]
        $files += [ordered]@{ name = $name; file = $entry }
    }
    $published = Get-VbCableFile (Join-Path $env:SystemRoot ('INF\' + $PublishedInf))
    Assert-VbCableFile $published $pins['vbMmeCable64_win10.inf'][0] $pins['vbMmeCable64_win10.inf'][1]
    [ordered]@{ published_inf = $PublishedInf; provider = [string]$packages[0].ProviderName
        version = [string]$packages[0].Version; original_inf = $original
        published_file = $published; files = $files }
}
function New-VbCableSystemDriverMismatch([object[]]$Rows, [string]$Expected, $Observed, [string]$Stage) {
    $failure = [Management.Automation.RuntimeException]::new('The actual system-driver image differs from its owned service.')
    try {
        $bounded = {
            param($Value)
            if ($null -eq $Value) { return $null }
            $text = [string]$Value
            if ($text.Length -gt 1024) {
                return [ordered]@{ status = 'NOT_PRINTED_OVER_DIAGNOSTIC_BOUND'; utf16_units = $text.Length }
            }
            $text
        }
        $reported = @()
        foreach ($row in @($Rows | Select-Object -First 4)) {
            $reported += [ordered]@{ raw_path_name = (& $bounded $row.PathName)
                native_state = (& $bounded $row.State) }
        }
        $observation = [ordered]@{
            schema = 1; status = 'OBSERVED_BEFORE_REFUSAL'; comparison = $Stage
            original_row_count = $Rows.Count; reported_rows = $reported
            omitted_rows = [Math]::Max(0, $Rows.Count - $reported.Count)
            expected_service_image = (& $bounded $Expected)
            resolved_system_driver_image = (& $bounded $Observed)
        }
        $json = ConvertTo-Json -InputObject $observation -Depth 6 -Compress
        $line = 'VBCABLE_SYSTEM_DRIVER_OBSERVATION ' + $json
        if ([Text.Encoding]::UTF8.GetByteCount($line + [Environment]::NewLine) -gt 65536) {
            throw 'The native mismatch diagnostic exceeds its output bound.'
        }
        # Information/host output cannot become a returned ownership record.
        Write-Host $line
    } catch {
        # A diagnostic problem must not replace the original ownership refusal.
        $failure.Data['VBCABLE_DIAGNOSTIC_ERROR'] = $_.Exception.ToString()
    }
    $failure
}
function Get-VbCableOwnership([string]$DeviceId, [switch]$AllowUnhealthy) {
    if ($DeviceId -cnotmatch '^ROOT\\[A-Z0-9_-]{1,128}\\[A-Z0-9_-]{1,128}$') {
        throw 'An exact native root-enumerated device identity is required.'
    }
    $native = @(Get-CimInstance Win32_PnPEntity | Where-Object { $_.PNPDeviceID -ceq $DeviceId })
    if ($native.Count -ne 1 -or $native[0].Service -cne 'VBAudioVACMME') { throw 'The native adapter identity changed.' }
    $hardware = @(Get-VbCableDeviceProperty $DeviceId 'DEVPKEY_Device_HardwareIds')
    $service = Get-VbCableDeviceProperty $DeviceId 'DEVPKEY_Device_Service'
    $class = [string](Get-VbCableDeviceProperty $DeviceId 'DEVPKEY_Device_ClassGuid')
    $driver = [string](Get-VbCableDeviceProperty $DeviceId 'DEVPKEY_Device_Driver')
    $inf = [string](Get-VbCableDeviceProperty $DeviceId 'DEVPKEY_Device_DriverInfPath')
    $version = [string](Get-VbCableDeviceProperty $DeviceId 'DEVPKEY_Device_DriverVersion')
    if ($hardware.Count -ne 1 -or $hardware[0] -cne 'VBAudioVACWDM' -or $service -cne 'VBAudioVACMME' -or
        $class.Trim('{}') -ine '4d36e96c-e325-11ce-bfc1-08002be10318' -or
        $driver -notmatch '^\{4d36e96c-e325-11ce-bfc1-08002be10318\}\\[0-9]{4}$' -or $version -cne '3.5.2.0') {
        throw 'The native hardware/service/class/software-key/version identity changed.'
    }
    $software = Get-ItemProperty -LiteralPath ('HKLM:\SYSTEM\CurrentControlSet\Control\Class\' + $driver)
    if ($software.InfPath -cne $inf -or $software.DriverVersion -cne $version -or
        $software.Driver -cne 'vbaudio_cable64_win10.sys') { throw 'The actual device software key differs.' }
    $serviceKey = Get-ItemProperty -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Services\VBAudioVACMME'
    if ($serviceKey.Type -ne 1 -or $serviceKey.Start -ne 3 -or $serviceKey.ErrorControl -ne 1) {
        throw 'The native kernel service configuration changed.'
    }
    $image = Resolve-VbCableImage ([string]$serviceKey.ImagePath) $env:SystemRoot
    $package = Get-VbCablePackageEvidence $inf
    if ([IO.Path]::GetDirectoryName($image) -cne [IO.Path]::GetDirectoryName($package.original_inf)) {
        throw 'The service image and INF do not belong to the same actual DriverStore directory.'
    }
    $systemDriver = @(Get-CimInstance Win32_SystemDriver -Filter "Name = 'VBAudioVACMME'")
    if ($systemDriver.Count -ne 1) {
        throw (New-VbCableSystemDriverMismatch -Rows $systemDriver -Expected $image -Observed $null -Stage 'ROW_COUNT')
    }
    $systemDriverImage = Resolve-VbCableImage ([string]$systemDriver[0].PathName) $env:SystemRoot
    # Both operands already passed the exact absolute DIRID13 image guards.
    # CIM may spell the same ordinary Windows component as system32.
    if (-not [string]::Equals($systemDriverImage, $image, [StringComparison]::OrdinalIgnoreCase)) {
        throw (New-VbCableSystemDriverMismatch -Rows $systemDriver -Expected $image -Observed $systemDriverImage -Stage 'RESOLVED_IMAGE')
    }
    if ($null -eq $native[0].ConfigManagerErrorCode) { throw 'The native device health code is missing.' }
    $errorCode = [int]$native[0].ConfigManagerErrorCode
    if (-not $AllowUnhealthy -and ($errorCode -ne 0 -or $systemDriver[0].State -cne 'Running')) {
        throw 'The actual VBCABLE adapter or kernel driver is not healthy and running.'
    }
    [ordered]@{
        schema = 1; device_id = $DeviceId; hardware_ids = $hardware
        service = $service; class_guid = ([Guid]$class).ToString('B')
        driver_key = $driver; driver_version = $version
        service_image_raw = [string]$serviceKey.ImagePath; service_image = $image
        service_type = [int]$serviceKey.Type; service_start = [int]$serviceKey.Start
        service_error_control = [int]$serviceKey.ErrorControl
        package = $package
        device_status = [ordered]@{ PNPDeviceID = $DeviceId; ConfigManagerErrorCode = $errorCode }
        driver_state = [string]$systemDriver[0].State
    }
}
function Assert-VbCableOwnershipEqual($Expected, $Observed) {
    # Status may change while shutting down; removal authority is the complete
    # literal device, service, software-key, package and resolved-image identity.
    foreach ($key in @('schema', 'device_id', 'service', 'class_guid', 'driver_key', 'driver_version',
                       'service_image_raw', 'service_image', 'service_type', 'service_start', 'service_error_control')) {
        if ($Expected.$key -cne $Observed.$key) { throw "Owned VBCABLE identity changed: $key" }
    }
    if (($Expected.hardware_ids -join '|') -cne ($Observed.hardware_ids -join '|') -or
        (ConvertTo-Json -InputObject $Expected.package -Depth 8 -Compress) -cne
        (ConvertTo-Json -InputObject $Observed.package -Depth 8 -Compress)) {
        throw 'Owned VBCABLE hardware or actual package file identity changed.'
    }
}
function Assert-VbCableExclusivePackage([string]$Inf, [string]$DeviceId) {
    $users = @(Get-CimInstance Win32_PnPSignedDriver | Where-Object { $_.InfName -ceq $Inf })
    if (@($users | Where-Object { $_.DeviceID -cne $DeviceId }).Count -ne 0) {
        throw 'Another native device uses the owned OEM driver package; retaining it.'
    }
    $matching = @(Get-CimInstance Win32_PnPEntity -Filter "Service = 'VBAudioVACMME'")
    if (@($matching | Where-Object { $_.PNPDeviceID -cne $DeviceId }).Count -ne 0) {
        throw 'Another native device uses the owned kernel service; retaining it.'
    }
}
function Initialize-OwnedVbCableEndpoint {
    $baseline = Get-VbCableInventory
    Assert-VbCableAbsent $baseline
    $audioDirectory = Join-Path $work 'audio'
    $null = New-Item -ItemType Directory -Path $audioDirectory
    $packageDirectory = Join-Path $audioDirectory 'package'
    $os = [Environment]::OSVersion.Version
    $hostVersion = '2:' + $os.Major + '.' + $os.Minor + '.' + $os.Build
    $audio = [ordered]@{
        schema = 1; status = 'FAIL'; preparation = 'ordinary_signed_vbcable_pack46_x64_driver'
        official_source = 'https://vb-audio.com/Cable/'
        license_source = 'https://vb-audio.com/Services/licensing.htm'
        source_commit = $env:GITHUB_SHA; work_directory = $work; windows_directory = $env:SystemRoot; initial_state = 'ABSENT'
        capture_backend = 'wasapi-loopback'; signing_policy = 'UNCHANGED'
        trust_store_changes = 'NOT_RUN'; default_audio_route_changes = 'NOT_RUN'
        physical_hearing = 'NOT_RUN'; run_id = $env:GITHUB_RUN_ID; run_attempt = $env:GITHUB_RUN_ATTEMPT
        initial_device_ids = $baseline.all_device_ids
        archive = $null; package_inventory = @(); files = @(); signatures = @()
        kernel_verifications = @(); kernel_policy_status = 'NOT_RUN'; signtool = $null; devcon = $null
        kernel_verification_scope = 'CURRENT_HOST_KERNEL_POLICY'; host_os_version = $hostVersion
        explicit_os_target_qualification = 'NOT_QUALIFIED'
        install_started = $false; installation = $null; device_ids = @(); device_status = @()
        ownership = $null; error = $null; cleanup_notes = @()
    }
    Save-AudioReceipt $audio
    $locks = [Collections.Generic.List[object]]::new()
    $tool = $null; $devcon = $null; $primary = $null
    try {
        $archive = Join-Path $audioDirectory 'VBCABLE_Driver_Pack46.zip'
        $audio.archive = Receive-VbCableArchive $archive
        $locks.Add([IO.File]::Open($archive, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read))
        $audio.package_inventory = @(Expand-VbCableArchive $archive $packageDirectory)
        $pins = Get-VbCablePins
        foreach ($name in $pins.Keys) {
            $path = Join-Path $packageDirectory $name
            $locks.Add([IO.File]::Open($path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read))
            $file = Get-VbCableFile $path
            Assert-VbCableFile $file $pins[$name][0] $pins[$name][1]
            $audio.files += [ordered]@{ name = $name; file = $file }
        }
        $plan = @(Get-VbCableVerificationPlan ([IO.File]::ReadAllText((Join-Path $packageDirectory 'vbMmeCable64_win10.inf'))))
        foreach ($name in @('vbaudio_cable64_win10.cat', 'vbaudio_cable64_win10.sys', 'vbaudio_cable64arm_win10.sys')) {
            $signature = Get-AuthenticodeSignature -LiteralPath (Join-Path $packageDirectory $name)
            $audio.signatures += [ordered]@{ file = $name; status = [string]$signature.Status
                signature_type = [string]$signature.SignatureType
                subject = if ($null -eq $signature.SignerCertificate) { $null } else { $signature.SignerCertificate.Subject }
                thumbprint = if ($null -eq $signature.SignerCertificate) { $null } else { $signature.SignerCertificate.Thumbprint } }
            Save-AudioReceipt $audio
            if ($signature.Status -ne [System.Management.Automation.SignatureStatus]::Valid -or $null -eq $signature.SignerCertificate) {
                throw "Ordinary Windows signature validation rejected VBCABLE $name."
            }
        }
        $tool = Open-VbCableSignTool
        $audio.signtool = $tool.Observation
        foreach ($check in $plan) {
            # Use Microsoft's documented /kp and /kp /c forms. The observed
            # SDK rejects /o with this kernel-policy route before verification.
            # The host version is evidence, not explicit target-OS qualification.
            $arguments = @('verify', '/kp', '/v')
            $policy = $null
            $catalogEvidence = $null
            if ($null -ne $check.catalog) {
                $catalogPath = Join-Path $packageDirectory $check.catalog
                $arguments += @('/c', $catalogPath)
                $catalogEvidence = Get-VbCableFile $catalogPath
            }
            $memberPath = Join-Path $packageDirectory $check.file
            $arguments += $memberPath
            $result = Invoke-VbCableProcess $tool.Observation.path $arguments (Join-Path $work ('vbcable-kernel-' + $audio.kernel_verifications.Count + '.log')) 30
            $verdict = [ordered]@{
                file = $check.file; catalog = $check.catalog; os_policy = $policy; arguments = $arguments
                file_evidence = (Get-VbCableFile $memberPath); catalog_evidence = $catalogEvidence
                result = $result
            }
            $audio.kernel_verifications += $verdict
            Save-AudioReceipt $audio
            Write-Output ('VBCABLE_KERNEL_RESULT ' + (ConvertTo-Json -InputObject $verdict -Depth 8 -Compress))
            if ($result.exit_code -ne 0) { throw 'Current-run ordinary Windows kernel-policy verification rejected the VBCABLE package.' }
        }
        if ($audio.kernel_verifications.Count -ne 4) { throw 'The complete current-run catalog/member verification is missing.' }
        $audio.kernel_policy_status = 'PASS'
        $devconPath = Join-Path $audioDirectory 'devcon-x64.exe'
        $audio.devcon = Copy-InstalledWdkDevCon $devconPath
        $devcon = Open-QualifiedDevCon $devconPath
        Assert-DevConCopyIdentity $audio.devcon.copied $devcon.Observation
        $audio.devcon.used = $devcon.Observation
        # This second native absence check runs immediately before installation.
        # Neither an old inspector receipt nor another run can authorize this path.
        Assert-VbCableAbsent (Get-VbCableInventory)
        foreach ($entry in $audio.files) {
            $actual = Get-VbCableFile $entry.file.path
            Assert-VbCableFile $actual $entry.file.bytes $entry.file.sha256
        }
        Start-Service AudioEndpointBuilder
        Start-Service Audiosrv
        $audio.install_started = $true
        Save-AudioReceipt $audio
        $audio.installation = Invoke-VbCableProcess $devconPath @('install', (Join-Path $packageDirectory 'vbMmeCable64_win10.inf'), 'VBAudioVACWDM') (Join-Path $work 'vbcable-install.log') 60
        Save-AudioReceipt $audio
        if ($audio.installation.exit_code -ne 0) { throw 'The ordinary VBCABLE installation failed or requested a reboot.' }
        $deadline = [Diagnostics.Stopwatch]::StartNew()
        $devices = @()
        do {
            $devices = @(Get-CimInstance Win32_PnPEntity -Filter "Service = 'VBAudioVACMME'")
            if ($devices.Count -eq 1 -and $devices[0].ConfigManagerErrorCode -eq 0) { break }
            Start-Sleep -Milliseconds 250
        } while ($deadline.Elapsed.TotalSeconds -lt 20)
        if ($devices.Count -ne 1 -or $devices[0].ConfigManagerErrorCode -ne 0 -or
            $baseline.all_device_ids -ccontains [string]$devices[0].PNPDeviceID) {
            throw 'Exactly one new healthy native VBCABLE adapter is required.'
        }
        $audio.ownership = Get-VbCableOwnership ([string]$devices[0].PNPDeviceID)
        $audio.device_ids = @($audio.ownership.device_id)
        $audio.device_status = @($audio.ownership.device_status)
        Assert-VbCableExclusivePackage $audio.ownership.package.published_inf $audio.ownership.device_id
        $audio.status = 'PASS'
    } catch {
        $primary = $_; $audio.error = $_.Exception.ToString()
        foreach ($key in @('VBCABLE_RESOURCE_CLEANUP_ERRORS', 'VBCABLE_PROCESS_CLEANUP_ERROR')) {
            if ($_.Exception.Data.Contains($key)) { $audio.cleanup_notes += @($_.Exception.Data[$key]) }
        }
        throw
    }
    finally {
        # A partial installation never earns PASS. Capture complete ownership if
        # available so cleanup can remove only the exact newly created device.
        if ($audio.install_started -and $null -eq $audio.ownership) {
            try {
                $partial = @(Get-CimInstance Win32_PnPEntity -Filter "Service = 'VBAudioVACMME'")
                if ($partial.Count -eq 1 -and $baseline.all_device_ids -cnotcontains [string]$partial[0].PNPDeviceID) {
                    $audio.ownership = Get-VbCableOwnership ([string]$partial[0].PNPDeviceID) -AllowUnhealthy
                    $audio.device_ids = @($audio.ownership.device_id)
                    $audio.device_status = @($audio.ownership.device_status)
                }
            } catch { Write-Warning ('Partial device ownership could not be proved; cleanup must retain it: ' + $_.Exception.Message) }
        }
        $releaseErrors = @()
        foreach ($owner in @($devcon, $tool)) {
            if ($null -ne $owner) {
                try { $owner.Stream.Dispose() } catch { $releaseErrors += $_.Exception.Message }
            }
        }
        foreach ($stream in $locks) {
            try { $stream.Dispose() } catch { $releaseErrors += $_.Exception.Message }
        }
        if ($releaseErrors.Count -ne 0) {
            $audio.cleanup_notes += $releaseErrors
            $audio.status = 'FAIL'
            if ($null -eq $primary) { $audio.error = 'Owned prerequisite file cleanup failed: ' + ($releaseErrors -join '; ') }
            else { Write-Warning ('Owned prerequisite file cleanup also failed: ' + ($releaseErrors -join '; ')) }
        }
        try { Save-AudioReceipt $audio }
        catch {
            if ($null -eq $primary) { throw }
            Write-Warning ('Saving audio failure evidence also failed: ' + $_.Exception.Message)
        }
        if ($releaseErrors.Count -ne 0 -and $null -eq $primary) { throw $audio.error }
    }
}
function Open-VbCableServiceResidueKey {
    # This is the sole native boundary for the diagnostic. No caller-supplied
    # path, write access, subkey traversal or service-manager operation exists.
    [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey(
        'SYSTEM\CurrentControlSet\Services\VBAudioVACMME', $false)
}
function Get-VbCableServiceResidue {
    $key = $null; $primary = $null; $result = $null
    try {
        $key = Open-VbCableServiceResidueKey
        $result = [ordered]@{ schema = 1
            path = 'HKLM:\SYSTEM\CurrentControlSet\Services\VBAudioVACMME'
            status = 'KEY_ABSENT_AT_READ'; access = 'READ_ONLY'; recursive = $false
            maximum_values = 32; maximum_subkeys = 16; maximum_name_utf16_units = 256
            maximum_value_utf16_units = 1024; maximum_multi_strings = 8
            value_count = 0; subkey_count = 0; values = @(); subkeys = @()
            value_inventory = 'NOT_READ_KEY_ABSENT'; subkey_inventory = 'NOT_READ_KEY_ABSENT' }
        if ($null -ne $key) {
            $result.status = 'OBSERVED_AFTER_ORIGINAL_REFUSAL'
            $result.value_count = [int]$key.ValueCount
            $result.subkey_count = [int]$key.SubKeyCount
            if ($result.value_count -lt 0 -or $result.subkey_count -lt 0) {
                throw 'The service residue inventory has an invalid count.'
            }
            $known = @{
                Type = @('DWord'); Start = @('DWord'); ErrorControl = @('DWord')
                Tag = @('DWord'); DelayedAutoStart = @('DWord'); DeleteFlag = @('DWord')
                ImagePath = @('String', 'ExpandString'); DisplayName = @('String', 'ExpandString')
                Description = @('String', 'ExpandString'); ObjectName = @('String', 'ExpandString')
                Group = @('String'); DependOnService = @('MultiString')
                DependOnGroup = @('MultiString'); Owners = @('MultiString')
            }
            $result.value_inventory = 'NOT_READ_OVER_COUNT_BOUND'
            if ($result.value_count -le $result.maximum_values) {
                $names = @()
                if ($result.value_count -ne 0) { $names = @($key.GetValueNames()) }
                if ($names.Count -gt $result.maximum_values) {
                    throw 'The service residue value inventory grew beyond its bound.'
                }
                $result.value_inventory = 'OBSERVED_BOUNDED_NAMES_AND_KINDS'
                foreach ($name in $names) {
                    if ($name.Length -gt $result.maximum_name_utf16_units) {
                        $result.values += [ordered]@{ name_status = 'NOT_PRINTED_OVER_NAME_BOUND'
                            name_utf16_units = $name.Length; kind = 'NOT_READ_OVER_NAME_BOUND' }
                        continue
                    }
                    $kind = $key.GetValueKind($name).ToString()
                    $row = [ordered]@{ name = $name; kind = $kind; value_status = 'NOT_READ_NOT_ALLOWLISTED' }
                    if ($known.ContainsKey($name)) {
                        $row.value_status = 'NOT_READ_UNEXPECTED_KIND'
                        if ($known[$name] -ccontains $kind) {
                            # Retain environment placeholders literally; this never
                            # expands a service path or reads an executable.
                            $value = $key.GetValue($name, $null,
                                [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
                            $row.value_status = 'NOT_PRINTED_OVER_VALUE_BOUND_OR_TYPE_CHANGED'
                            if ($kind -ceq 'DWord' -and $value -is [int]) {
                                $row.value = $value; $row.value_status = 'OBSERVED'
                            } elseif (($kind -ceq 'String' -or $kind -ceq 'ExpandString') -and
                                $value -is [string] -and $value.Length -le $result.maximum_value_utf16_units) {
                                $row.value = $value; $row.value_status = 'OBSERVED'
                            } elseif ($kind -ceq 'MultiString' -and $value -is [string[]] -and
                                $value.Count -le $result.maximum_multi_strings) {
                                $units = 0
                                foreach ($part in $value) { $units += $part.Length }
                                if ($units -le $result.maximum_value_utf16_units) {
                                    $row.value = @($value); $row.value_status = 'OBSERVED'
                                }
                            }
                        }
                    }
                    $result.values += $row
                }
            }
            $result.subkey_inventory = 'NOT_READ_OVER_COUNT_BOUND'
            if ($result.subkey_count -le $result.maximum_subkeys) {
                $names = @()
                if ($result.subkey_count -ne 0) { $names = @($key.GetSubKeyNames()) }
                if ($names.Count -gt $result.maximum_subkeys) {
                    throw 'The service residue subkey inventory grew beyond its bound.'
                }
                $result.subkey_inventory = 'OBSERVED_IMMEDIATE_NAMES_ONLY'
                foreach ($name in $names) {
                    if ($name.Length -le $result.maximum_name_utf16_units) {
                        $result.subkeys += $name
                    } else {
                        $result.subkeys += [ordered]@{ status = 'NOT_PRINTED_OVER_NAME_BOUND'
                            utf16_units = $name.Length }
                    }
                }
            }
        }
    } catch { $primary = $_ }
    finally { Close-VbCableResources @($key) $primary }
    if ($null -ne $primary) { throw $primary }
    $result
}

function New-VbCableCleanupMismatch($Deleted, $Owned) {
    $failure = [Management.Automation.RuntimeException]::new('The exact owned service, software key or package remains; no cleanup PASS is claimed.')
    try {
        $bounded = {
            param($Value)
            if ($null -eq $Value) { return $null }
            $text = [string]$Value
            if ($text.Length -gt 1024) {
                return [ordered]@{ status = 'NOT_PRINTED_OVER_DIAGNOSTIC_BOUND'; utf16_units = $text.Length }
            }
            $text
        }
        # These are explicitly later read-only observations, not a substitute
        # for the original guard or permission to remove an additional object.
        $packages = @(Get-WindowsDriver -Online | Where-Object { $_.Driver -ceq $Owned.package.published_inf })
        $servicePath = 'HKLM:\SYSTEM\CurrentControlSet\Services\VBAudioVACMME'
        $softwarePath = 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\' + $Owned.driver_key
        $servicePresent = Test-Path -LiteralPath $servicePath
        $softwarePresent = Test-Path -LiteralPath $softwarePath
        $states = @(Get-CimInstance Win32_SystemDriver -Filter "Name='VBAudioVACMME'")
        $stateRows = @()
        foreach ($row in @($states | Select-Object -First 4)) {
            $stateRows += [ordered]@{ name = (& $bounded $row.Name)
                state = (& $bounded $row.State); path_name = (& $bounded $row.PathName) }
        }
        $packageRows = @()
        foreach ($row in @($packages | Select-Object -First 4)) {
            $packageRows += [ordered]@{ published_inf = (& $bounded $row.Driver)
                original_file_name = (& $bounded $row.OriginalFileName) }
        }
        try { $serviceDetails = Get-VbCableServiceResidue }
        catch {
            $serviceDetails = [ordered]@{ schema = 1; status = 'READ_FAILED'
                path = 'HKLM:\SYSTEM\CurrentControlSet\Services\VBAudioVACMME'
                access = 'READ_ONLY'; recursive = $false
                error = (& $bounded $_.Exception.ToString()) }
            $failure.Data['VBCABLE_SERVICE_KEY_DIAGNOSTIC_ERROR'] = $_.Exception.ToString()
        }
        $observation = [ordered]@{ schema = 1; status = 'OBSERVED_AFTER_ORIGINAL_REFUSAL'
            service_key_details = $serviceDetails
            delete_driver_exit_code = $Deleted.exit_code
            expected_published_inf = (& $bounded $Owned.package.published_inf)
            expected_device_id = (& $bounded $Owned.device_id)
            remaining_published_inf_count = $packages.Count; reported_packages = $packageRows
            service_key_present = [bool]$servicePresent; software_key_present = [bool]$softwarePresent
            expected_software_key = (& $bounded $softwarePath)
            native_driver_row_count = $states.Count; reported_native_driver_rows = $stateRows
            omitted_package_rows = [Math]::Max(0, $packages.Count - $packageRows.Count)
            omitted_native_rows = [Math]::Max(0, $states.Count - $stateRows.Count)
            additional_removal = 'NOT_RUN'; cleanup_permission = 'REFUSED' }
        $json = ConvertTo-Json -InputObject $observation -Depth 7 -Compress
        $line = 'VBCABLE_CLEANUP_OBSERVATION ' + $json
        if ([Text.Encoding]::UTF8.GetByteCount($line + [Environment]::NewLine) -gt 65536) {
            throw 'The cleanup diagnostic exceeds its output bound.'
        }
        $failure.Data['VBCABLE_CLEANUP_OBSERVATION'] = $json
        Write-Host $line
    } catch {
        $failure.Data['VBCABLE_DIAGNOSTIC_ERROR'] = $_.Exception.ToString()
    }
    $failure
}

function Get-VbCableCleanupClock {
    [double][Diagnostics.Stopwatch]::GetTimestamp() / [double][Diagnostics.Stopwatch]::Frequency
}
function Wait-VbCableCleanupInterval { Start-Sleep -Milliseconds 250 }
function Wait-VbCableRegistrySettlement($Owned) {
    # Windows service removal is asynchronous. Only observe the two exact
    # previously-owned keys; do not stop/delete a service, remove registry
    # values or infer settlement from a successful deletion request.
    $started = Get-VbCableCleanupClock
    $observations = [Collections.Generic.List[object]]::new()
    while ($true) {
        $servicePresent = Test-Path -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Services\VBAudioVACMME'
        $softwarePresent = Test-Path -LiteralPath ('HKLM:\SYSTEM\CurrentControlSet\Control\Class\' + $Owned.driver_key)
        $elapsed = (Get-VbCableCleanupClock) - $started
        $observations.Add([ordered]@{
            elapsed_seconds = $elapsed; service_key_present = [bool]$servicePresent
            software_key_present = [bool]$softwarePresent })
        if (-not $servicePresent -and -not $softwarePresent) {
            $status = 'OBSERVED_ABSENCE'
            break
        }
        if ($elapsed -ge 15 -or $observations.Count -ge 64) {
            $status = 'RESIDUE_AT_DEADLINE'
            break
        }
        Wait-VbCableCleanupInterval
    }
    [ordered]@{
        schema = 1; status = $status; maximum_seconds = 15
        maximum_observations = 64; elapsed_seconds = $elapsed
        observations = @($observations.ToArray()); additional_removal = 'NOT_RUN'
        scope = 'EXACT_PREVIOUSLY_OWNED_SERVICE_AND_SOFTWARE_KEYS'
    }
}

function Remove-OwnedVbCableEndpoint($Receipt) {
    if ($Receipt.preparation -cne 'ordinary_signed_vbcable_pack46_x64_driver' -or
        $Receipt.run_id -cne $env:GITHUB_RUN_ID -or $Receipt.run_attempt -cne $env:GITHUB_RUN_ATTEMPT -or
        $Receipt.work_directory -cne $work -or $Receipt.initial_state -cne 'ABSENT' -or
        -not ($Receipt.install_started -is [bool])) {
        throw 'Refusing VBCABLE cleanup without exact current-run ownership.'
    }
    $pending = Join-Path $work 'vbcable-cleanup-pending.json'
    if (Test-Path -LiteralPath $pending -PathType Leaf) {
        $state = [IO.File]::ReadAllText($pending) | ConvertFrom-Json
        if ($state.schema -ne 1 -or $state.status -cne 'SETTLED' -or
            $state.source_commit -cne $env:GITHUB_SHA -or $state.run_id -cne $env:GITHUB_RUN_ID -or
            $state.run_attempt -cne $env:GITHUB_RUN_ATTEMPT -or $state.work_directory -cne $work) {
            throw 'An exact native command owner remains unconfirmed; retaining its device and package.'
        }
        $request = Get-VbCableFile $state.request.path
        if ($request.path -cne $state.request.path -or $request.bytes -ne $state.request.bytes -or
            $request.sha256 -cne $state.request.sha256 -or
            [IO.Path]::GetDirectoryName($request.path) -cne $work -or
            [IO.Path]::GetFileName($request.path) -cnotmatch '^vbcable-(kernel-[0-3]|install|remove-device|delete-package)\.log\.request\.json$') {
            throw 'The retained cleanup marker no longer identifies its exact owned command.'
        }
        $response = $request.path.Substring(0, $request.path.Length - '.request.json'.Length) + '.process.json'
        $null = Get-VbCableSettlement $response $request.path (Join-Path $PSScriptRoot 'windows_prerequisite_command.py')
    }
    $primary = $null
    try {
        if (-not $Receipt.install_started) {
            Assert-VbCableAbsent (Get-VbCableInventory)
            $Receipt | Add-Member -NotePropertyName cleanup -NotePropertyValue 'PASS_NO_INSTALL' -Force
            return
        }
        if ($null -eq $Receipt.ownership -or @($Receipt.device_ids).Count -ne 1 -or
            $Receipt.device_ids[0] -cne $Receipt.ownership.device_id -or
            @($Receipt.initial_device_ids) -ccontains $Receipt.ownership.device_id) {
            throw 'The partial installation has no complete new-device ownership; retaining it.'
        }
        $owned = $Receipt.ownership
        $actual = Get-VbCableOwnership $owned.device_id -AllowUnhealthy
        Assert-VbCableOwnershipEqual $owned $actual
        Assert-VbCableExclusivePackage $owned.package.published_inf $owned.device_id
        $pnputil = Join-Path $env:SystemRoot 'System32\pnputil.exe'
        $removed = Invoke-VbCableProcess $pnputil @('/remove-device', $owned.device_id) (Join-Path $work 'vbcable-remove-device.log') 30
        $Receipt | Add-Member -NotePropertyName device_removal -NotePropertyValue $removed -Force
        if ($removed.exit_code -ne 0 -or
            @(Get-CimInstance Win32_PnPEntity | Where-Object { $_.PNPDeviceID -ceq $owned.device_id }).Count -ne 0) {
            throw 'The exact owned VBCABLE device was not removed normally.'
        }
        # Recheck package bytes after device removal, then ask Windows to delete
        # this one published INF without /force, /uninstall, wildcard or reboot.
        $package = Get-VbCablePackageEvidence $owned.package.published_inf
        if ((ConvertTo-Json -InputObject $package -Depth 8 -Compress) -cne
            (ConvertTo-Json -InputObject $owned.package -Depth 8 -Compress)) { throw 'The owned package changed during cleanup.' }
        Assert-VbCableExclusivePackage $owned.package.published_inf $owned.device_id
        $deleted = Invoke-VbCableProcess $pnputil @('/delete-driver', $owned.package.published_inf) (Join-Path $work 'vbcable-delete-package.log') 30
        $Receipt | Add-Member -NotePropertyName package_removal -NotePropertyValue $deleted -Force
        if ($deleted.exit_code -eq 0) {
            $settlement = Wait-VbCableRegistrySettlement $owned
            $Receipt | Add-Member -NotePropertyName cleanup_registry_settlement -NotePropertyValue $settlement -Force
            if ($settlement.status -cne 'OBSERVED_ABSENCE') {
                throw (New-VbCableCleanupMismatch $deleted $owned)
            }
        }
        if ($deleted.exit_code -ne 0 -or
            @(Get-WindowsDriver -Online | Where-Object { $_.Driver -ceq $owned.package.published_inf }).Count -ne 0 -or
            (Test-Path -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Services\VBAudioVACMME') -or
            (Test-Path -LiteralPath ('HKLM:\SYSTEM\CurrentControlSet\Control\Class\' + $owned.driver_key))) {
            throw (New-VbCableCleanupMismatch $deleted $owned)
        }
        $Receipt | Add-Member -NotePropertyName cleanup -NotePropertyValue 'PASS' -Force
    } catch {
        $primary = $_
        $Receipt | Add-Member -NotePropertyName cleanup -NotePropertyValue 'FAIL' -Force
        $Receipt | Add-Member -NotePropertyName cleanup_error -NotePropertyValue $_.Exception.ToString() -Force
        throw
    } finally {
        try { Save-AudioReceipt $Receipt }
        catch {
            if ($null -eq $primary) { throw }
            Write-Warning ('Saving owned cleanup failure also failed: ' + $_.Exception.Message)
        }
    }
}
