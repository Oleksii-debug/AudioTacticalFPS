param(
    [Parameter(Mandatory = $true)][string]$WorkDirectory,
    [Parameter(Mandatory = $true)][string]$EvidenceDirectory
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
Set-StrictMode -Version Latest

# Read-only qualification. Downloaded executables and drivers are never run,
# staged, installed, or trusted. Only the existing Microsoft SDK verifier runs.
if (-not $IsWindows -or $env:GITHUB_ACTIONS -cne 'true' -or
    $env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or $env:RUNNER_OS -cne 'Windows') {
    throw 'This inspection requires a disposable GitHub-hosted Windows runner.'
}
$runnerRoot = [IO.Path]::GetFullPath($env:RUNNER_TEMP).TrimEnd('\') + '\'
$work = [IO.Path]::GetFullPath($WorkDirectory)
$evidence = [IO.Path]::GetFullPath($EvidenceDirectory)
if (-not $work.StartsWith($runnerRoot, [StringComparison]::OrdinalIgnoreCase) -or
    (Test-Path -LiteralPath $work)) {
    throw 'Use a new absent inspection directory inside RUNNER_TEMP.'
}
New-Item -ItemType Directory -Path $work | Out-Null
New-Item -ItemType Directory -Force -Path $evidence | Out-Null
$receipt = [ordered]@{
    schema = 1; status = 'INCOMPLETE'; source_commit = $env:GITHUB_SHA
    run_id = $env:GITHUB_RUN_ID; run_attempt = $env:GITHUB_RUN_ATTEMPT
    operating_system = [Environment]::OSVersion.VersionString
    work_directory = $work; scope = 'READ_ONLY_PACKAGE_SIGNATURE_INSPECTION'
    downloaded_code_execution = 'NOT_RUN'; driver_installation = 'NOT_RUN'
    trust_store_changes = 'NOT_RUN'; signing_policy_changes = 'NOT_RUN'
    application_build = 'NOT_RUN'; application_install = 'NOT_RUN'
    nvda_execution = 'NOT_RUN'; native_audio_acceptance = 'NOT_RUN'
    official_sources = @(
        'https://github.com/duncanthrax/scream/tree/aa11ca9127c52dbd84879547ce6609b4ba02522a',
        'https://vb-audio.com/Cable/',
        'https://vb-audio.com/Services/licensing.htm',
        'https://learn.microsoft.com/en-us/windows-hardware/drivers/devtest/signtool'
    )
    downloads = @(); files = @(); authenticode = @(); kernel_verifications = @()
    verification_plan = $null
    signtool = $null; error = $null
}
function Save-Receipt {
    $receipt | ConvertTo-Json -Depth 12 |
        Set-Content -Encoding utf8 -LiteralPath (Join-Path $evidence 'package-signatures.json')
}
function Get-FileEvidence([string]$path, [string]$relative) {
    $item = Get-Item -LiteralPath $path -Force
    if (-not ($item -is [IO.FileInfo]) -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Only ordinary files may be inspected.'
    }
    return [ordered]@{
        path = $relative; bytes = $item.Length
        sha256 = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
    }
}
function Get-SignatureEvidence([string]$path, [string]$relative) {
    $signature = Get-AuthenticodeSignature -LiteralPath $path
    $signer = $signature.SignerCertificate
    $timestamp = $signature.TimeStamperCertificate
    return [ordered]@{
        path = $relative; status = [string]$signature.Status
        status_message = $signature.StatusMessage; signature_type = [string]$signature.SignatureType
        signer = if ($null -eq $signer) { $null } else {
            [ordered]@{ subject = $signer.Subject; issuer = $signer.Issuer
                thumbprint = $signer.Thumbprint; not_before = $signer.NotBefore.ToUniversalTime().ToString('o')
                not_after = $signer.NotAfter.ToUniversalTime().ToString('o') }
        }
        timestamp_signer = if ($null -eq $timestamp) { $null } else {
            [ordered]@{ subject = $timestamp.Subject; issuer = $timestamp.Issuer
                thumbprint = $timestamp.Thumbprint; not_before = $timestamp.NotBefore.ToUniversalTime().ToString('o')
                not_after = $timestamp.NotAfter.ToUniversalTime().ToString('o') }
        }
    }
}
function Receive-InspectionFile([string]$url, [string]$destination, [long]$maximum,
                                [Nullable[long]]$expectedBytes, [string]$expectedHash) {
    $handler = [Net.Http.HttpClientHandler]::new()
    $handler.AllowAutoRedirect = $false
    $client = [Net.Http.HttpClient]::new($handler)
    $client.Timeout = [TimeSpan]::FromSeconds(60)
    $response = $null; $inputStream = $null; $outputStream = $null
    $deadline = [Threading.CancellationTokenSource]::new([TimeSpan]::FromSeconds(90))
    try {
        $response = $client.GetAsync($url, [Net.Http.HttpCompletionOption]::ResponseHeadersRead, $deadline.Token).GetAwaiter().GetResult()
        if ([int]$response.StatusCode -ne 200) { throw "Unexpected download status for $url." }
        if ($null -ne $response.Content.Headers.ContentLength -and
            $response.Content.Headers.ContentLength -gt $maximum) { throw 'Download exceeds the inspection bound.' }
        $inputStream = $response.Content.ReadAsStreamAsync($deadline.Token).GetAwaiter().GetResult()
        $outputStream = [IO.FileStream]::new($destination, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
        $buffer = [byte[]]::new(65536); [long]$total = 0
        while (($count = $inputStream.ReadAsync($buffer, 0, $buffer.Length, $deadline.Token).GetAwaiter().GetResult()) -ne 0) {
            $total += $count
            if ($total -gt $maximum) { throw 'Download exceeds the inspection bound.' }
            $outputStream.Write($buffer, 0, $count)
        }
        $outputStream.Flush($true)
        $outputStream.Dispose(); $outputStream = $null
        $entry = Get-FileEvidence $destination ([IO.Path]::GetRelativePath($work, $destination))
        if ($null -ne $expectedBytes -and $entry.bytes -ne $expectedBytes) { throw 'Pinned source size mismatch.' }
        if ($expectedHash -and $entry.sha256 -cne $expectedHash) { throw 'Pinned source hash mismatch.' }
        $receipt.downloads += [ordered]@{ source = $url; file = $entry
            pin = if ($expectedHash) { 'PREVIOUSLY_REVIEWED_EXACT_BYTES' } else { 'OBSERVED_FOR_REVIEW_ONLY' } }
        Save-Receipt
    } finally {
        if ($null -ne $outputStream) { $outputStream.Dispose() }
        if ($null -ne $inputStream) { $inputStream.Dispose() }
        if ($null -ne $response) { $response.Dispose() }
        $client.Dispose(); $handler.Dispose(); $deadline.Dispose()
    }
}
function Get-InspectionPlan([object[]]$Inventory) {
    # Every existing comparison is retained. For N admitted files, standalone
    # SYS/CAT checks number at most N, and CAT x (SYS/INF) pairs at most N^2/4.
    [int]$maximumFiles = 80
    [int]$maximumChecks = $maximumFiles + [int][Math]::Floor(
        ([double]$maximumFiles * $maximumFiles) / 4)
    if ($null -eq $Inventory -or $Inventory.Count -gt $maximumFiles) {
        throw 'Unexpected extracted file count.'
    }
    $checks = [Collections.Generic.List[object]]::new()
    foreach ($file in $Inventory | Where-Object { $_.Extension -in @('.sys', '.cat') }) {
        $checks.Add([ordered]@{ file = $file.FullName; catalog = $null })
    }
    foreach ($catalog in $Inventory | Where-Object { $_.Extension -eq '.cat' }) {
        foreach ($member in $Inventory | Where-Object {
            $_.Extension -in @('.sys', '.inf') -and $_.DirectoryName -eq $catalog.DirectoryName }) {
            $checks.Add([ordered]@{ file = $member.FullName; catalog = $catalog.FullName })
        }
    }
    if ($checks.Count -gt $maximumChecks) {
        throw 'Catalog verification plan exceeds the admitted inventory bound.'
    }
    return [ordered]@{
        maximum_file_count = $maximumFiles
        maximum_check_count = $maximumChecks
        checks = @($checks.ToArray())
    }
}
function Write-InspectionJson([string]$Kind, [object]$Value) {
    $json = ConvertTo-Json -InputObject $Value -Depth 12 -Compress
    if ([Text.Encoding]::UTF8.GetByteCount($json) -gt 16384) {
        throw 'An inspection stdout record exceeds its 16 KiB bound.'
    }
    Write-Output ($Kind + ' ' + $json)
}
$toolOwner = $null
try {
    $sdkRoot = Join-Path ([Environment]::GetEnvironmentVariable('ProgramFiles(x86)')) 'Windows Kits\10\bin'
    $candidates = @(Get-ChildItem -LiteralPath $sdkRoot -Directory |
        Where-Object { $_.Name -cmatch '^10\.0\.\d+\.\d+$' -and
            -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) } |
        Sort-Object { [version]$_.Name } -Descending)
    if ($candidates.Count -gt 64) { throw 'Unexpected Windows SDK inventory.' }
    $signtool = $null
    foreach ($version in $candidates) {
        $candidate = Join-Path $version.FullName 'x64\signtool.exe'
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { $signtool = $candidate; break }
    }
    if (-not $signtool) { throw 'An installed x64 Microsoft SDK SignTool is required.' }
    $toolOwner = [IO.FileStream]::new($signtool, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    $toolFile = Get-FileEvidence $signtool $signtool
    $toolSignature = Get-SignatureEvidence $signtool $signtool
    if ($toolSignature.status -cne 'Valid' -or $null -eq $toolSignature.signer -or
        $toolSignature.signer.subject -notmatch '(^|,\s*)O=Microsoft Corporation(,|$)') {
        throw 'The existing SDK SignTool requires ordinary valid Microsoft Authenticode trust.'
    }
    $receipt.signtool = [ordered]@{ file = $toolFile; signature = $toolSignature
        version = [Diagnostics.FileVersionInfo]::GetVersionInfo($signtool).FileVersion }

    $scream = Join-Path $work 'scream'
    New-Item -ItemType Directory -Path $scream | Out-Null
    $revision = 'aa11ca9127c52dbd84879547ce6609b4ba02522a'
    foreach ($pin in @(
        @('Scream.inf', 2467, 'fa8680796299d8e67fb3336577b92f1562974c1e90f3c81fe2ab6ad7cb0f540c'),
        @('Scream.sys', 37592, '2a904d9b09162beac9e975330f29712e009a710828e8cb6c63a6c2eff9152ce1'),
        @('scream.cat', 7270, '7154ae3ac1a65b1bcf400f1eedb3074c4c018b44a66e3230fc3943b02ceb0737')
    )) {
        Receive-InspectionFile "https://raw.githubusercontent.com/duncanthrax/scream/$revision/Install/driver/x64/$($pin[0])" (Join-Path $scream $pin[0]) 1048576 $pin[1] $pin[2]
    }
    $archive = Join-Path $work 'VBCABLE_Driver_Pack46.zip'
    Receive-InspectionFile 'https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip' $archive 8388608 $null ''
    $cable = Join-Path $work 'vbcable46'
    New-Item -ItemType Directory -Path $cable | Out-Null
    $zip = [IO.Compression.ZipFile]::OpenRead($archive)
    try {
        if ($zip.Entries.Count -lt 1 -or $zip.Entries.Count -gt 64) { throw 'Unexpected driver package entry count.' }
        [long]$expanded = 0
        [long]$actualExpanded = 0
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
            if ($entry.Length -gt 16777216 -or $expanded -gt 33554432) { throw 'Expanded package exceeds the inspection bound.' }
            $destination = [IO.Path]::GetFullPath((Join-Path $cable $relative))
            if (-not $destination.StartsWith($cable + '\', [StringComparison]::OrdinalIgnoreCase)) {
                throw 'An archive member escapes the owned directory.'
            }
            if ($relative.EndsWith('/')) {
                if ($entry.Length -ne 0) { throw 'An archive directory cannot contain bytes.' }
                New-Item -ItemType Directory -Force -Path $destination | Out-Null
            } else {
                New-Item -ItemType Directory -Force -Path ([IO.Path]::GetDirectoryName($destination)) | Out-Null
                $memberInput = $null; $memberOutput = $null
                try {
                    $memberInput = $entry.Open()
                    $memberOutput = [IO.FileStream]::new($destination, [IO.FileMode]::CreateNew,
                                                        [IO.FileAccess]::Write, [IO.FileShare]::None)
                    $buffer = [byte[]]::new(65536)
                    [long]$actualMember = 0
                    while (($count = $memberInput.Read($buffer, 0, $buffer.Length)) -ne 0) {
                        $actualMember += $count
                        $actualExpanded += $count
                        if ($actualMember -gt $entry.Length -or $actualMember -gt 16777216 -or
                            $actualExpanded -gt 33554432) {
                            throw 'Actual expanded bytes exceed the declared or absolute inspection bounds.'
                        }
                        $memberOutput.Write($buffer, 0, $count)
                    }
                    if ($actualMember -ne $entry.Length) { throw 'Actual archive member size differs from its declaration.' }
                    $memberOutput.Flush($true)
                } finally {
                    if ($null -ne $memberOutput) { $memberOutput.Dispose() }
                    if ($null -ne $memberInput) { $memberInput.Dispose() }
                }
            }
        }
    } finally { $zip.Dispose() }

    $files = @(Get-ChildItem -LiteralPath $scream, $cable -File -Recurse | Sort-Object FullName)
    $plan = Get-InspectionPlan -Inventory $files
    $checks = $plan.checks
    foreach ($file in $files) {
        $relative = [IO.Path]::GetRelativePath($work, $file.FullName)
        $receipt.files += Get-FileEvidence $file.FullName $relative
        if ($file.Extension -in @('.sys', '.cat', '.exe', '.dll')) {
            $receipt.authenticode += Get-SignatureEvidence $file.FullName $relative
        }
        if ($file.Extension -eq '.inf') {
            $contents = [IO.File]::ReadAllText($file.FullName)
            if ($contents.Length -gt 131072) { throw 'Unexpected INF size.' }
            [ordered]@{ path = $relative; content = $contents } | ConvertTo-Json -Depth 3 |
                Add-Content -Encoding utf8 -LiteralPath (Join-Path $evidence 'driver-inf.ndjson')
        }
    }
    Save-Receipt
    $os = [Environment]::OSVersion.Version
    $target = '2:' + $os.Major + '.' + $os.Minor + '.' + $os.Build
    $receipt.verification_plan = [ordered]@{
        inventory_file_count = $files.Count
        maximum_file_count = $plan.maximum_file_count
        kernel_check_count = $checks.Count
        maximum_check_count = $plan.maximum_check_count
    }
    Save-Receipt
    Write-InspectionJson 'INSPECTION_INVENTORY' ([ordered]@{
        source_commit = $receipt.source_commit
        verification_plan = $receipt.verification_plan
        downloads = $receipt.downloads
        signtool = $receipt.signtool
    })
    foreach ($entry in $receipt.files) {
        Write-InspectionJson 'INSPECTION_FILE' $entry
    }
    foreach ($entry in $receipt.authenticode) {
        Write-InspectionJson 'INSPECTION_AUTHENTICODE' $entry
    }
    foreach ($check in $checks) {
        $arguments = @('verify', '/kp', '/v', '/o', $target)
        if ($check.catalog) { $arguments += @('/c', $check.catalog) }
        $arguments += $check.file
        $logName = 'kernel-signature-' + $receipt.kernel_verifications.Count + '.txt'
        $lines = @(& $signtool @arguments 2>&1 | ForEach-Object { [string]$_ })
        $code = $LASTEXITCODE
        $lines | Set-Content -Encoding utf8 -LiteralPath (Join-Path $evidence $logName)
        $verdict = [ordered]@{
            file = [IO.Path]::GetRelativePath($work, $check.file)
            catalog = if ($check.catalog) { [IO.Path]::GetRelativePath($work, $check.catalog) } else { $null }
            os_policy = $target; exit_code = $code; log = $logName
        }
        $receipt.kernel_verifications += $verdict
        Save-Receipt
        Write-InspectionJson 'INSPECTION_KERNEL_RESULT' $verdict
    }
    $receipt.status = 'INSPECTED'
} catch {
    $receipt.error = $_.Exception.ToString()
    throw
} finally {
    Save-Receipt
    if ($null -ne $toolOwner) { $toolOwner.Dispose() }
}
Write-InspectionJson 'INSPECTION_COMPLETE' ([ordered]@{
    source_commit = $receipt.source_commit; status = $receipt.status
    verification_plan = $receipt.verification_plan
    completed_kernel_verifications = $receipt.kernel_verifications.Count
    successful_kernel_verifications = @($receipt.kernel_verifications | Where-Object { $_.exit_code -eq 0 }).Count
    failed_kernel_verifications = @($receipt.kernel_verifications | Where-Object { $_.exit_code -ne 0 }).Count
    driver_installation = $receipt.driver_installation
    trust_store_changes = $receipt.trust_store_changes
    signing_policy_changes = $receipt.signing_policy_changes
    nvda_execution = $receipt.nvda_execution
    native_audio_acceptance = $receipt.native_audio_acceptance
})
Write-Output 'INSPECTED: original package bytes and ordinary kernel-signing verdicts retained; no driver, NVDA, or application was installed or run.'
