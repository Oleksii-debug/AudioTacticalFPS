param(
    [Parameter(Mandatory=$true)][string]$PolicyPath,
    [Parameter(Mandatory=$true)][string]$PlanPath,
    [Parameter(Mandatory=$true)][string]$Output
)
$ErrorActionPreference = 'Stop'
$SourceCommit = '14003785610c18b625a24cdd12f6ce65115f8159'
$SourceTree = 'bb836a361fb1afee0854ca05186c9cfb8a31fb56'
$ReceiverBlob = 'a630beaca662425033a67902b4347205682a30ba'
$policySha = '460c970d120585488357a234eaeb7f5bf09bc1a369659e58226a4df4f018d2ac'
$planSha = '96e1fb6d2c00d2111ef5b82226f8bfe23e40029df30b043a2ffda89289af3f82'
$record = [ordered]@{
    schema='resonance.hymt-received-program-binding-observation/1'
    status='STARTED'; original_run=47378703130; original_job=145200631979
    original_head='c183d1bf44b4218a4c2f7291c5f42cf91c1c8206'
    original_plan_sha256=$planSha; original_policy_sha256=$policySha
    run_id=$env:GITHUB_RUN_ID; run_attempt=$env:GITHUB_RUN_ATTEMPT
    workflow_commit=$env:GITHUB_SHA; image_os=$env:ImageOS; image_version=$env:ImageVersion
    runner_os=$env:RUNNER_OS; powershell=$PSVersionTable.PSVersion.ToString()
    original_historical_expected_strings='NOT_RETAINED'
    historical_mismatch_cause='NOT_ESTABLISHED'
    scope='ORIGINAL_FIXED_PLAN_AND_PURE_BINDING_FUNCTION_ONLY'
    original_policy_main_executed=$false; firewall_mutation=$false
    application_or_model_execution=$false; original_native_outcome='NOT_RUN'
    original_outcome=$null; instrumented_outcome=$null; observation=$null; primary_error=$null
}
$primary = $null
try {
    if ($env:RUNNER_OS -cne 'Windows' -or $env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or
        $PSVersionTable.PSEdition -cne 'Core') {
        throw 'This read-only observation requires the original hosted Windows PowerShell 7 route.'
    }
    $file = Get-Item -LiteralPath $PolicyPath -ErrorAction Stop
    if ($file.PSIsContainer -or $file.Length -ne 26969 -or
        ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'The original policy source shape differs.'
    }
    $held = [IO.FileStream]::new($file.FullName, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try {
        $raw = [byte[]]::new(26969)
        $offset = 0
        while ($offset -lt $raw.Length) {
            $count = $held.Read($raw, $offset, $raw.Length - $offset)
            if ($count -le 0) { throw 'The original policy source ended prematurely.' }
            $offset += $count
        }
        if ($held.ReadByte() -ne -1 -or $held.Length -ne $raw.Length) { throw 'The held policy length changed.' }
        $hasher = [Security.Cryptography.SHA256]::Create()
        try { $actualSha = [BitConverter]::ToString($hasher.ComputeHash($raw)).Replace('-', '').ToLowerInvariant() }
        finally { $hasher.Dispose() }
        if ($actualSha -cne $policySha) { throw 'The exact policy source bytes differ.' }
        $source = [Text.UTF8Encoding]::new($false, $true).GetString($raw)
        $tokens = $null; $errors = $null
        $ast = [Management.Automation.Language.Parser]::ParseInput($source, [ref]$tokens, [ref]$errors)
        if (@($errors).Count -ne 0) { throw 'The original policy does not parse.' }
        $functions = @{}
        foreach ($name in @('Read-BoundedJson','Get-ReceivedProgramBinding')) {
            $matches = @($ast.FindAll({
                param($node)
                $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq $name
            }, $true))
            if ($matches.Count -ne 1) { throw 'The exact original function is missing or duplicated.' }
            $functions[$name] = $matches[0].Extent.Text
            . ([scriptblock]::Create($functions[$name]))
        }
        # No statement from the original policy main is evaluated.
        $Plan = Read-BoundedJson $PlanPath 16668 $planSha
        if ((Get-Item -LiteralPath $PlanPath).Length -ne 16668 -or
            $Plan.schema -cne 'resonance.received-core-hymt3-plan/1' -or
            $Plan.application_commit -cne $SourceCommit -or $Plan.application_tree -cne $SourceTree -or
            $Plan.work -cne 'D:\a\_temp\hymt3-installed-47378703130-1' -or
            @($Plan.firewall_programs).Count -ne 29) {
            throw 'The immutable original failed plan differs.'
        }
        # The original caller logged this exact Work value; paths are not created or resolved on this host.
        $Work = $Plan.work
        $record.controller_command_source = (Get-Command python -CommandType Application -ErrorAction Stop).Source
        $record.system_root = $env:SystemRoot
        function Invoke-BindingObservation([string]$FunctionName) {
            try {
                $binding = & $FunctionName $Plan
                return [ordered]@{ accepted=$true; binding=$binding; error_type=$null; error_message=$null }
            } catch {
                return [ordered]@{ accepted=$false; binding=$null
                    error_type=$_.Exception.GetType().FullName; error_message=$_.Exception.Message }
            }
        }
        $normal = Invoke-BindingObservation 'Get-ReceivedProgramBinding'
        $record.original_outcome = $normal
        $needle = '    foreach ($program in $programs) {'
        $original = $functions['Get-ReceivedProgramBinding']
        if ([regex]::Matches($original, [regex]::Escape($needle)).Count -ne 1) {
            throw 'The exact original program-loop boundary differs.'
        }
        $capture = @'
    $script:BindingObservation = [ordered]@{
        work=$Work; receiver_work=$coreWork; bundle=$bundle
        controller_python=$controllerPython; system_root=$env:SystemRoot
        native_executable_count=$executableCount; expected_count=$expected.Count
        original_count=$programs.Count; expected_programs=@($expected.ToArray())
        rows=@(foreach ($candidate in $programs) {
            $canonical = [IO.Path]::GetFullPath($candidate)
            [ordered]@{
                original=$candidate; actual_type=$candidate.GetType().FullName
                is_rooted=[IO.Path]::IsPathRooted($candidate); canonical=$canonical
                canonical_equal=($candidate -ceq $canonical)
                expected_exact=@($expected | Where-Object { $_ -ceq $candidate })
                expected_ignore_case=@($expected | Where-Object { $_ -ieq $candidate })
                exact_count=@($expected | Where-Object { $_ -ceq $candidate }).Count
                ignore_case_count=@($expected | Where-Object { $_ -ieq $candidate }).Count
            }
        })
    }
'@
        $copy = $original.Replace('function Get-ReceivedProgramBinding(', 'function Observe-ReceivedProgramBinding(')
        $copy = $copy.Replace($needle, $capture + [char]10 + $needle)
        $inverse = $copy.Replace($capture + [char]10 + $needle, $needle).Replace(
            'function Observe-ReceivedProgramBinding(', 'function Get-ReceivedProgramBinding(')
        if ($inverse -cne $original) { throw 'The read-only observation changed original function bytes.' }
        . ([scriptblock]::Create($copy))
        $script:BindingObservation = $null
        $observed = Invoke-BindingObservation 'Observe-ReceivedProgramBinding'
        $record.instrumented_outcome = $observed
        $record.observation = $script:BindingObservation
        if ($normal.accepted -ne $observed.accepted -or
            $normal.error_type -cne $observed.error_type -or $normal.error_message -cne $observed.error_message) {
            throw 'The read-only observation changed the original function outcome.'
        }
        if ($normal.accepted) {
            foreach ($name in @('bundle','controller_python','receiver_work')) {
                if ($normal.binding.$name -cne $observed.binding.$name) { throw 'The admitted binding changed.' }
            }
            if (($normal.binding.programs -join [char]10) -cne ($observed.binding.programs -join [char]10) -or
                -not [object]::ReferenceEquals($normal.binding.core, $observed.binding.core)) {
                throw 'The admitted original program/core object changed.'
            }
        }
        if ($null -eq $record.observation -or $record.observation.rows.Count -ne 29 -or
            $record.observation.expected_count -ne 29 -or $record.observation.native_executable_count -ne 22) {
            throw 'The complete original 29-path observation was not reached.'
        }
        $record.status = 'OBSERVED_ORIGINAL_BINDING_ONLY'
    } finally { $held.Dispose() }
} catch {
    $primary = $_
    $record.status = 'OBSERVATION_FAILED'
    $record.primary_error = $_.Exception.Message
} finally {
    try {
        $text = ($record | ConvertTo-Json -Depth 40) + [char]10
        $encoded = [Text.UTF8Encoding]::new($false, $true).GetBytes($text)
        if ($encoded.Length -gt 131072 -or (Test-Path -LiteralPath $Output)) {
            throw 'The bounded original observation output is oversized or already exists.'
        }
        $outputStream = [IO.FileStream]::new($Output, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
        try { $outputStream.Write($encoded, 0, $encoded.Length); $outputStream.Flush($true) }
        finally { $outputStream.Dispose() }
        $hasher = [Security.Cryptography.SHA256]::Create()
        try { $digest = [BitConverter]::ToString($hasher.ComputeHash($encoded)).Replace('-', '').ToLowerInvariant() }
        finally { $hasher.Dispose() }
        $base64 = [Convert]::ToBase64String($encoded)
        $parts = [int][Math]::Ceiling($base64.Length / 8192.0)
        Write-Output ('HYMT_BINDING_RECORD ' + (@{bytes=$encoded.Length;sha256=$digest;parts=$parts;encoding='EXACT_RAW_BASE64'} | ConvertTo-Json -Compress))
        for ($index=0; $index -lt $parts; $index++) {
            $count = [Math]::Min(8192, $base64.Length - $index*8192)
            Write-Output ('HYMT_BINDING_PART ' + (@{part=$index;base64=$base64.Substring($index*8192,$count)} | ConvertTo-Json -Compress))
        }
    } catch {
        if ($null -eq $primary) { $primary = $_ }
        else { try { [Console]::Error.WriteLine('Secondary observation retention failure: ' + $_.Exception.Message) } catch {} }
    }
}
if ($null -ne $primary) { throw $primary }
