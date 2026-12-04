param(
    [Parameter(Mandatory=$true)][string]$Policy,
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{64}$')][string]$PolicySha256,
    [Parameter(Mandatory=$true)][string]$Output
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
if ($PSVersionTable.PSVersion.Major -lt 7 -or [Environment]::OSVersion.Platform -ne 'Win32NT') {
    throw 'Run these original held-file and Windows-path contracts under PowerShell7 on Windows.'
}
function Require([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
}
function Digest([byte[]]$Raw) {
    $hash = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($hash.ComputeHash($Raw)).Replace('-', '').ToLowerInvariant() }
    finally { $hash.Dispose() }
}
$policyItem = Get-Item -LiteralPath $Policy -ErrorAction Stop
Require (-not $policyItem.PSIsContainer -and $policyItem.Length -le 65536 -and
    -not ($policyItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) 'Use the exact ordinary bounded policy source.'
$policyRaw = [IO.File]::ReadAllBytes($policyItem.FullName)
Require ((Digest $policyRaw) -ceq $PolicySha256) 'The independently pinned policy bytes changed.'
$parseTokens = $null; $parseErrors = $null
$policyAst = [Management.Automation.Language.Parser]::ParseInput(
    [Text.UTF8Encoding]::new($false,$true).GetString($policyRaw), [ref]$parseTokens, [ref]$parseErrors)
Require (@($parseErrors).Count -eq 0) 'The complete actual policy source does not parse.'
$wanted = @('Read-BoundedJson','Get-ReceivedProgramBinding','Read-ReceivedCoreProof')
$definitions = @($policyAst.FindAll({
    param($node)
    $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -cin $wanted
}, $true))
Require ($definitions.Count -eq 3 -and
    @(Compare-Object ($wanted | Sort-Object) ($definitions.Name | Sort-Object)).Count -eq 0) 'The exact three read-only functions are required.'
$selected = ($definitions | Sort-Object { $_.Extent.StartOffset } | ForEach-Object { $_.Extent.Text }) -join [Environment]::NewLine
# Only these three fixed read/derivation functions execute. The policy body and every firewall command remain inert.
. ([scriptblock]::Create($selected))
$SourceCommit = '14003785610c18b625a24cdd12f6ce65115f8159'
$SourceTree = 'bb836a361fb1afee0854ca05186c9cfb8a31fb56'
$ReceiverBlob = 'a630beaca662425033a67902b4347205682a30ba'
$testRoot = Join-Path ([IO.Path]::GetTempPath()) ('hymt-received-policy-' + [guid]::NewGuid().ToString('N'))
$Product = Join-Path $testRoot 'synthetic product'
$Work = Join-Path $testRoot 'synthetic HyMT'
$receiverWork = Join-Path $testRoot 'synthetic core'
$bundle = Join-Path $receiverWork 'received/Universal-Research-Library'
$controllerPython = [IO.Path]::GetFullPath((@(Get-Command python -CommandType Application -ErrorAction Stop)[0]).Source)
$oldEnvironment = @{}
foreach ($name in @('GITHUB_SHA','GITHUB_RUN_ID','GITHUB_RUN_ATTEMPT')) {
    $oldEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
$env:GITHUB_SHA = '1111111111111111111111111111111111111111'
$env:GITHUB_RUN_ID = '1234567'
$env:GITHUB_RUN_ATTEMPT = '1'
foreach ($path in @($Product,$Work,$bundle,(Join-Path $receiverWork 'evidence'))) {
    $null = [IO.Directory]::CreateDirectory($path)
}
function Save-Original([string]$Name, $Value) {
    $path = Join-Path $receiverWork $Name
    $raw = [Text.UTF8Encoding]::new($false).GetBytes(($Value | ConvertTo-Json -Depth 25 -Compress) + [char]10)
    [IO.File]::WriteAllBytes($path,$raw)
    return @{ bytes=$raw.Length; sha256=(Digest $raw) }
}
function Read-Synthetic([string]$Name) {
    return ([IO.File]::ReadAllText((Join-Path $receiverWork $Name),[Text.UTF8Encoding]::new($false,$true)) |
        ConvertFrom-Json -AsHashtable)
}
function New-SyntheticPlan {
    $corePlan = [ordered]@{
        schema='resonance.canonical-core-receiver-plan/1'; operation='native-core'
        application_commit=$SourceCommit; application_tree=$SourceTree
        workflow_commit=$env:GITHUB_SHA; run_id=$env:GITHUB_RUN_ID; run_attempt=$env:GITHUB_RUN_ATTEMPT
        product=$Product; work=$receiverWork; bundle=[IO.Path]::GetFullPath($bundle)
        bundle_manifest_sha256=('a' * 64); controller_python=@{path=$controllerPython}
    }
    $corePlanPin = Save-Original 'native-core-plan.json' $corePlan
    $identity = [ordered]@{ full_shipped_python_files=480; identity=[ordered]@{
        python_files=480; scope='SYNTHETIC FILE CONTRACT ONLY' } }
    $native = [ordered]@{
        schema='resonance.canonical-core-native/1'; status='PASS'
        source_commit=$SourceCommit; source_tree=$SourceTree; plan_sha256=$corePlanPin.sha256
        bundle_manifest_sha256=$corePlan.bundle_manifest_sha256
        source_unchanged=$true; complete_bundle_unchanged=$true
        installed_identity_before=$identity; installed_identity_after=$identity
    }
    $profiles = @('Domain','Private','Public' | ForEach-Object { [ordered]@{name=$_;enabled='True'} })
    $nativePolicy = [ordered]@{
        schema='resonance.canonical-receiver.firewall/1'; status='ENFORCED_BEFORE_AND_AFTER'; operation='native-core'
        source_commit=$SourceCommit; source_tree=$SourceTree; plan_sha256=$corePlanPin.sha256
        controller_passed=$true; primary_error=$null; cleanup_errors=@(); profiles_modified_by_probe=$false
        original_persistent_profiles=$profiles; final_persistent_profiles=$profiles
        removed_rule_names=@('synthetic-0','synthetic-1','synthetic-2','synthetic-3')
    }
    $proofs = [ordered]@{
        'native-core-plan.json'=$corePlanPin
        'evidence/native-core.json'=(Save-Original 'evidence/native-core.json' $native)
        'evidence/firewall-native-core-final.json'=(Save-Original 'evidence/firewall-native-core-final.json' $nativePolicy)
    }
    $nativeFiles = [ordered]@{}
    $programs = [System.Collections.Generic.List[string]]::new()
    foreach ($name in @('runtime/python.exe','runtime/pythonw.exe','.venv/Scripts/python.exe','.venv/Scripts/pythonw.exe')) {
        $programs.Add([IO.Path]::GetFullPath((Join-Path $bundle $name)))
    }
    $programs.Add($controllerPython)
    $programs.Add([IO.Path]::GetFullPath((Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe')))
    $programs.Add([IO.Path]::GetFullPath((Join-Path $env:SystemRoot 'SysWOW64/WindowsPowerShell/v1.0/powershell.exe')))
    foreach ($index in 0..21) {
        $name = 'native/synthetic-' + $index.ToString('D2') + '.exe'
        $nativeFiles[$name] = @{bytes=1;sha256=(Digest ([byte[]]@(120)))}
        $programs.Add([IO.Path]::GetFullPath((Join-Path (Join-Path $Work 'prepared') $name)))
    }
    $script:plan = [ordered]@{
        schema='resonance.received-core-hymt3-plan/1'; application_commit=$SourceCommit; application_tree=$SourceTree
        control=@{workflow_commit=$env:GITHUB_SHA}; product=$Product; work=$Work
        bundle=[IO.Path]::GetFullPath($bundle); bundle_manifest_sha256=$corePlan.bundle_manifest_sha256
        received_core=[ordered]@{work=$receiverWork;plan_sha256=$corePlanPin.sha256;proofs=$proofs;receiver_blob=$ReceiverBlob}
        native_files=$nativeFiles; firewall_programs=@($programs)
    }
}
function Refuses([scriptblock]$Body,[string]$Pattern) {
    $caught = $null
    try { $null = & $Body } catch { $caught = $_ }
    Require ($null -ne $caught) 'The original invalid input was admitted.'
    Require ($caught.Exception.Message -match $Pattern) ('Unexpected refusal: ' + $caught.Exception.Message)
}
$cases = @(
    @{name='exact same-core paths and complete real-file receipts';body={
        New-SyntheticPlan
        $binding = Get-ReceivedProgramBinding $plan
        $proof = Read-ReceivedCoreProof $binding
        Require ($binding.programs.Count -eq 29 -and $binding.bundle -ceq [IO.Path]::GetFullPath($bundle) -and
            $proof.plan_sha256 -ceq $plan.received_core.plan_sha256) 'The original valid file authority was not preserved.'
        Require (-not (Test-Path -LiteralPath (Join-Path $bundle 'runtime/python.exe'))) 'Synthetic executable bytes must never be created or executed.'
    }},
    @{name='foreign core and same-count foreign program refusal';body={
        New-SyntheticPlan
        $plan.bundle = Join-Path $Work 'bundle'
        Refuses { Get-ReceivedProgramBinding $plan } 'exact received bundle'
        New-SyntheticPlan
        $plan.firewall_programs[0] = Join-Path $Product 'foreign.exe'
        Refuses { Get-ReceivedProgramBinding $plan } 'outside the exact'
        New-SyntheticPlan
        $plan.received_core.work = Join-Path $Work 'nested-core'
        $plan.bundle = Join-Path $plan.received_core.work 'received/Universal-Research-Library'
        Refuses { Get-ReceivedProgramBinding $plan } 'must remain separate'
    }},
    @{name='native traversal and additional executable refusal';body={
        New-SyntheticPlan
        $row = $plan.native_files['native/synthetic-00.exe']
        $plan.native_files.Remove('native/synthetic-00.exe')
        $plan.native_files['native/../foreign.exe'] = $row
        Refuses { Get-ReceivedProgramBinding $plan } 'ordinary archive name'
        New-SyntheticPlan
        $plan.native_files['native/extra.exe'] = @{bytes=1;sha256=('a' * 64)}
        Refuses { Get-ReceivedProgramBinding $plan } 'must have 29 entries'
    }},
    @{name='actual same-size original proof overwrite';body={
        New-SyntheticPlan
        $binding = Get-ReceivedProgramBinding $plan
        $path = Join-Path $receiverWork 'native-core-plan.json'
        $raw = [IO.File]::ReadAllBytes($path)
        $text = [Text.UTF8Encoding]::new($false,$true).GetString($raw)
        $changed = [Text.UTF8Encoding]::new($false).GetBytes($text.Replace('native-core','native-corE'))
        Require ($raw.Length -eq $changed.Length -and (Digest $raw) -cne (Digest $changed)) 'The fixture must be a real same-size byte mutation.'
        [IO.File]::WriteAllBytes($path,$changed)
        Refuses { Read-ReceivedCoreProof $binding } 'same bytes used for JSON'
    }},
    @{name='rehashed foreign run remains outside authority';body={
        New-SyntheticPlan
        $record = Read-Synthetic 'native-core-plan.json'
        $record.run_id = 'another-run'
        $pin = Save-Original 'native-core-plan.json' $record
        $plan.received_core.plan_sha256 = $pin.sha256
        $plan.received_core.proofs['native-core-plan.json'] = $pin
        $binding = Get-ReceivedProgramBinding $plan
        Refuses { Read-ReceivedCoreProof $binding } 'another run'
    }},
    @{name='rehashed incomplete core or policy is refused';body={
        New-SyntheticPlan
        $record = Read-Synthetic 'evidence/native-core.json'
        $record.installed_identity_after.identity.python_files = 479
        $plan.received_core.proofs['evidence/native-core.json'] = Save-Original 'evidence/native-core.json' $record
        $binding = Get-ReceivedProgramBinding $plan
        Refuses { Read-ReceivedCoreProof $binding } 'installed-byte qualification'
        New-SyntheticPlan
        $record = Read-Synthetic 'evidence/firewall-native-core-final.json'
        $record.cleanup_errors = @('synthetic cleanup failure')
        $plan.received_core.proofs['evidence/firewall-native-core-final.json'] = Save-Original 'evidence/firewall-native-core-final.json' $record
        $binding = Get-ReceivedProgramBinding $plan
        Refuses { Read-ReceivedCoreProof $binding } 'cleanup must have completed'
    }},
    @{name='restore derivation needs no mutable payload or completed child';body={
        New-SyntheticPlan
        $before = Get-ReceivedProgramBinding $plan
        foreach ($name in $plan.received_core.proofs.Keys) { [IO.File]::Delete((Join-Path $receiverWork $name)) }
        $after = Get-ReceivedProgramBinding $plan
        Require (($before.programs | ConvertTo-Json -Compress) -ceq
            ($after.programs | ConvertTo-Json -Compress)) 'Restore-only fixed program derivation changed after a partial native failure.'
        Require ($after.bundle -ceq $before.bundle) 'Restore-only bundle scope changed.'
    }}
)
$results = [System.Collections.Generic.List[object]]::new()
$primary = $null
try {
    foreach ($case in $cases) {
        try {
            & $case.body
            $results.Add([ordered]@{case=$case.name;status='PASS'})
        } catch {
            $results.Add([ordered]@{case=$case.name;status='FAIL';error=$_.Exception.ToString();position=$_.InvocationInfo.PositionMessage})
            if ($null -eq $primary) { $primary = $_ }
        }
    }
    Require ($results.Count -eq 7) 'The complete seven cases did not finish.'
    Require ((Digest ([IO.File]::ReadAllBytes($Policy))) -ceq $PolicySha256) 'The policy source changed during the pure-function contracts.'
} catch {
    if ($null -eq $primary) { $primary = $_ }
} finally {
    foreach ($name in $oldEnvironment.Keys) { [Environment]::SetEnvironmentVariable($name,$oldEnvironment[$name],'Process') }
    try { if (Test-Path -LiteralPath $testRoot) { Remove-Item -LiteralPath $testRoot -Recurse -Force } }
    catch { if ($null -eq $primary) { $primary = $_ } else { $primary.Exception.Data['OwnedTestCleanup'] = $_.Exception.Message } }
    $report = [ordered]@{
        schema='resonance.received-hymt-policy-source-contracts/1'
        status=$(if ($null -eq $primary) {'PASS'} else {'FAIL'})
        tests=$results.Count; failures=@($results | Where-Object { $_.status -cne 'PASS' }).Count
        skipped=0; expected_failures=0; unexpected_successes=0; powershell=$PSVersionTable.PSVersion.ToString()
        policy_sha256=$PolicySha256; cases=@($results); firewall_actions='NOT_EXECUTED'
        model_inputs='NOT_ACQUIRED'; native_workstation='NOT_RUN'
        primary_error=$(if ($null -eq $primary) {$null} else {$primary.Exception.ToString()})
    }
    try {
        $encoded = [Text.UTF8Encoding]::new($false).GetBytes(($report | ConvertTo-Json -Depth 10) + [char]10)
        [IO.File]::WriteAllBytes([IO.Path]::GetFullPath($Output),$encoded)
        Write-Output ([Text.UTF8Encoding]::new($false,$true).GetString($encoded))
    } catch { if ($null -eq $primary) { $primary = $_ } else { $primary.Exception.Data['ContractReceipt'] = $_.Exception.Message } }
}
if ($null -ne $primary) { throw $primary }
