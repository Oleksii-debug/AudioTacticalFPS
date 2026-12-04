param(
    [Parameter(Mandatory=$true)][string]$Policy,
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{64}$')][string]$PolicySha256,
    [Parameter(Mandatory=$true)][string]$Work
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) {
    throw 'These actual readonly-share contracts require Windows.'
}
$Policy = [IO.Path]::GetFullPath($Policy)
$Work = [IO.Path]::GetFullPath($Work)
if (Test-Path -LiteralPath $Work) { throw 'Use one fresh source-contract directory.' }
$sourceItem = Get-Item -LiteralPath $Policy -Force
if ($sourceItem.PSIsContainer -or ($sourceItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
    $sourceItem.Length -le 0 -or $sourceItem.Length -gt 131072) { throw 'The source policy is not an ordinary bounded file.' }
$parent = $sourceItem.Directory
while ($null -ne $parent) {
    if (-not $parent.Exists -or ($parent.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'The policy source has a missing or reparse parent.'
    }
    $parent = $parent.Parent
}
$sourceLength = $sourceItem.Length
$sourceCreated = $sourceItem.CreationTimeUtc.Ticks
$sourceModified = $sourceItem.LastWriteTimeUtc.Ticks
$sourceStream = [IO.FileStream]::new($Policy, [IO.FileMode]::Open, [IO.FileAccess]::Read,
    [IO.FileShare]::Read, 1, [IO.FileOptions]::SequentialScan)
$heldFiles = [System.Collections.Generic.List[object]]::new()
$caseRows = [System.Collections.Generic.List[object]]::new()
$primary = $null
$cleanupNotes = [System.Collections.Generic.List[string]]::new()
function Read-PolicySource {
    $sourceStream.Position = 0
    if ($sourceStream.Length -ne $sourceLength) { throw 'The exact source policy length changed.' }
    $raw = [byte[]]::new([int]$sourceLength)
    $offset = 0
    while ($offset -lt $raw.Length) {
        $count = $sourceStream.Read($raw, $offset, $raw.Length - $offset)
        if ($count -le 0) { throw 'The exact source policy ended prematurely.' }
        $offset += $count
    }
    if ($sourceStream.ReadByte() -ne -1 -or $sourceStream.Length -ne $sourceLength) {
        throw 'The exact source policy grew.'
    }
    $hash = [Security.Cryptography.SHA256]::Create()
    try { $actual = [BitConverter]::ToString($hash.ComputeHash($raw)).Replace('-', '').ToLowerInvariant() }
    finally { $hash.Dispose() }
    $after = Get-Item -LiteralPath $Policy -Force
    if ($actual -cne $PolicySha256 -or $after.PSIsContainer -or
        ($after.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
        $after.Length -ne $sourceLength -or $after.CreationTimeUtc.Ticks -ne $sourceCreated -or
        $after.LastWriteTimeUtc.Ticks -ne $sourceModified) { throw 'The exact held source policy changed.' }
    return ,$raw
}
function Require-True([bool]$Value, [string]$Message) {
    if (-not $Value) { throw $Message }
}
function Write-Fixture([string]$Name, [byte[]]$Bytes) {
    $path = Join-Path $Work $Name
    $writer = [IO.FileStream]::new($path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    try { $writer.Write($Bytes, 0, $Bytes.Length); $writer.Flush($true) }
    finally { $writer.Dispose() }
    return $path
}
function Require-Refused([scriptblock]$Action, [string]$MessagePart) {
    $failure = $null
    try { $null = & $Action }
    catch { $failure = $_ }
    if ($null -eq $failure -or -not $failure.Exception.Message.Contains($MessagePart)) {
        throw ('The expected original refusal was not observed: ' + $MessagePart)
    }
}
function Run-Case([string]$Name, [scriptblock]$Action) {
    $failure = $null
    try { $null = & $Action }
    catch { $failure = $_ }
    finally {
        foreach ($row in $heldFiles) {
            try { $row.stream.Dispose() }
            catch {
                if ($null -eq $failure) { $failure = $_ }
                else { $failure.Exception.Data['FixtureClose'] = $_.Exception.Message }
            }
        }
        $heldFiles.Clear()
    }
    if ($null -ne $failure) { throw $failure }
    $caseRows.Add([pscustomobject]@{name=$Name; status='PASS'})
}
try {
    $sourceRaw = Read-PolicySource
    $sourceText = [Text.UTF8Encoding]::new($false, $true).GetString($sourceRaw)
    $tokens = $null; $parseErrors = $null
    $ast = [System.Management.Automation.Language.Parser]::ParseInput($sourceText, [ref]$tokens, [ref]$parseErrors)
    Require-True (@($parseErrors).Count -eq 0) 'The exact policy source did not parse.'
    $names = @('Assert-Ordinary','Hash-Bytes','Read-HeldBytes','Open-Held','Read-HeldStream','Open-HeldStream')
    foreach ($name in $names) {
        $definitions = @($ast.FindAll({
            param($node)
            $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq $name
        }, $true))
        Require-True ($definitions.Count -eq 1) ('The exact source function is missing or ambiguous: ' + $name)
        . ([scriptblock]::Create($definitions[0].Extent.Text))
    }
    $loops = @($ast.FindAll({
        param($node)
        $node -is [System.Management.Automation.Language.ForStatementAst] -and
            $node.Extent.Text.StartsWith('for ($index = $heldFiles.Count - 1; $index -ge 0; $index--)')
    }, $true))
    Require-True ($loops.Count -eq 1) 'The original mixed final held-file sweep is missing or ambiguous.'
    $finalSweep = [scriptblock]::Create($loops[0].Extent.Text)
    $null = Assert-Ordinary (Split-Path -Parent $Work) $true
    $null = [IO.Directory]::CreateDirectory($Work)
    Require-True (@(Get-ChildItem -LiteralPath $Work -Force).Count -eq 0) 'The fresh fixture directory is not empty.'
    $fixture = [byte[]]::new(1048613)
    [Random]::new(1307).NextBytes($fixture)
    $fixtureSha = Hash-Bytes $fixture
    Run-Case 'multi_buffer_readonly_hash_and_repeat' {
        $path = Write-Fixture 'multi-block.bin' $fixture
        $held = Open-HeldStream $path $fixture.Length $fixtureSha
        Require-True ($heldFiles.Count -eq 1 -and $held.stream.CanRead -and $held.stream.CanSeek -and
            -not $held.stream.CanWrite -and $held.stream_only -eq $true) 'The actual readonly stream was not retained.'
        Require-True ($held.PSObject.Properties.Name -notcontains 'raw') 'The executable holder retained a whole-file byte array.'
        Require-True ($held.stream.Position -eq 0) 'The initial whole hash did not reset the same descriptor.'
        $held.stream.Position = $held.stream.Length
        Read-HeldStream $held
        Require-True ($held.stream.Position -eq 0) 'The final whole hash did not reread and reset the same descriptor.'
    }
    Run-Case 'same_size_tail_change_is_refused_and_closed' {
        $changed = [byte[]]$fixture.Clone()
        $changed[$changed.Length - 1] = [byte]($changed[$changed.Length - 1] -bxor 1)
        $path = Write-Fixture 'changed-tail.bin' $changed
        Require-Refused { Open-HeldStream $path $fixture.Length $fixtureSha } 'The same held executable bytes changed.'
        Require-True ($heldFiles.Count -eq 0) 'A refused stream escaped into the admitted collection.'
        $writer = [IO.FileStream]::new($path, [IO.FileMode]::Open, [IO.FileAccess]::Write, [IO.FileShare]::None)
        $writer.Dispose()
    }
    Run-Case 'exact_size_and_ordinary_admission_refuse' {
        $path = Write-Fixture 'short.bin' ([byte[]]@(1,2,3))
        Require-Refused { Open-HeldStream $path 4 ('0' * 64) } 'The fixed executable length differs.'
        Require-Refused { Open-HeldStream $path 232610305 ('0' * 64) } 'An independently fixed bounded executable identity is required.'
        Require-Refused { Open-HeldStream $Work 3 ('0' * 64) } 'The exact ordinary file or directory is required.'
        Require-True ($heldFiles.Count -eq 0) 'A refused size or directory acquired an admitted stream.'
    }
    Run-Case 'held_windows_share_refuses_write_and_rename' {
        $path = Write-Fixture 'held-share.bin' $fixture
        $held = Open-HeldStream $path $fixture.Length $fixtureSha
        $writeDenied = $false
        try {
            $unexpected = [IO.FileStream]::new($path, [IO.FileMode]::Open, [IO.FileAccess]::Write, [IO.FileShare]::Read)
            $unexpected.Dispose()
        } catch { $writeDenied = $true }
        Require-True $writeDenied 'The real held readonly share allowed a writable handle.'
        $renamed = Join-Path $Work 'held-share-renamed.bin'
        Require-True (-not (Test-Path -LiteralPath $renamed)) 'The rename target is not fresh.'
        $renameDenied = $false
        try { [IO.File]::Move($path, $renamed) }
        catch { $renameDenied = $true }
        Require-True $renameDenied 'The real held readonly share allowed path replacement.'
        Read-HeldStream $held
        $held.stream.Dispose()
        $writer = [IO.FileStream]::new($path, [IO.FileMode]::Open, [IO.FileAccess]::Write, [IO.FileShare]::None)
        $writer.Dispose()
        [IO.File]::Move($path, $renamed)
        [IO.File]::Move($renamed, $path)
    }
    Run-Case 'original_mixed_small_and_stream_final_sweep' {
        $small = Write-Fixture 'small.json' ([Text.Encoding]::UTF8.GetBytes('{"fixture":true}'))
        $smallBytes = [IO.File]::ReadAllBytes($small)
        $smallRead = Open-Held $small 1024 (Hash-Bytes $smallBytes) $smallBytes.Length
        $large = Write-Fixture 'mixed-stream.bin' $fixture
        $largeHeld = Open-HeldStream $large $fixture.Length $fixtureSha
        Require-True ($smallRead.held.PSObject.Properties.Name -notcontains 'stream_only') 'The original holder was changed for this contract.'
        $cleanupErrors = [System.Collections.Generic.List[string]]::new()
        & $finalSweep
        Require-True ($cleanupErrors.Count -eq 0 -and -not $smallRead.held.stream.CanRead -and
            -not $largeHeld.stream.CanRead) 'The actual mixed final sweep did not recheck and close both original holder kinds.'
    }
    Run-Case 'final_sweep_keeps_primary_and_closes_remaining_stream' {
        $small = Write-Fixture 'closed-small.json' ([Text.Encoding]::UTF8.GetBytes('{"closed":true}'))
        $smallBytes = [IO.File]::ReadAllBytes($small)
        $smallRead = Open-Held $small 1024 (Hash-Bytes $smallBytes) $smallBytes.Length
        $large = Write-Fixture 'remaining-stream.bin' $fixture
        $largeHeld = Open-HeldStream $large $fixture.Length $fixtureSha
        $smallRead.held.stream.Dispose()
        $cleanupErrors = [System.Collections.Generic.List[string]]::new()
        $primary = [Exception]::new('Retained original operation failure')
        $originalPrimary = $primary
        & $finalSweep
        Require-True ($cleanupErrors.Count -eq 1 -and $cleanupErrors[0].StartsWith('Final held input: ') -and
            [object]::ReferenceEquals($primary, $originalPrimary) -and -not $largeHeld.stream.CanRead) 'A final held-input failure lost the primary or another retained stream.'
    }
    Require-True ($caseRows.Count -eq 6) 'The complete fixed source contract set did not run.'
    $null = Read-PolicySource
} catch { $primary = $_ }
finally {
    foreach ($row in $heldFiles) {
        try { $row.stream.Dispose() }
        catch { $cleanupNotes.Add(('Held fixture close: ' + $_.Exception.Message)) }
    }
    try { $sourceStream.Dispose() }
    catch { $cleanupNotes.Add(('Held policy close: ' + $_.Exception.Message)) }
}
if ($null -ne $primary) {
    if ($cleanupNotes.Count -ne 0) { $primary.Exception.Data['SourceContractCleanup'] = @($cleanupNotes) }
    throw $primary
}
if ($cleanupNotes.Count -ne 0) { throw ('Source contract cleanup failed: ' + ($cleanupNotes -join '; ')) }
$receipt = [ordered]@{
    schema='resonance.canonical-voice-policy-source/1'; status='PASS'; policy_sha256=$PolicySha256
    powershell=$PSVersionTable.PSVersion.ToString(); cases=$caseRows.ToArray(); passed=6; failed=0
    policy_bytes=$sourceLength; fixed_buffer_bytes=1048576; fixture_bytes=$fixture.Length
    actual_function_source='EXACT_HELD_POLICY_AST'; firewall_functions_executed=$false
    application_install='NOT_RUN'; models='NONE'; native_voice='NOT_RUN'
}
$report = Join-Path $Work 'result.json'
$reportRaw = [Text.UTF8Encoding]::new($false, $true).GetBytes(($receipt | ConvertTo-Json -Depth 8) + [Environment]::NewLine)
$reportStream = [IO.FileStream]::new($report, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
try { $reportStream.Write($reportRaw, 0, $reportRaw.Length); $reportStream.Flush($true) }
finally { $reportStream.Dispose() }
Write-Output ($receipt | ConvertTo-Json -Depth 8 -Compress)
