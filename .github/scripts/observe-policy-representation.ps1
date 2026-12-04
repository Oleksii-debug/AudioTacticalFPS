param([Parameter(Mandatory=$true)][ValidateSet('pwsh','winps')][string]$Label)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$OutputEncoding = [Console]::OutputEncoding
$root = $env:GITHUB_WORKSPACE
$policyPath = Join-Path $root '.github/scripts/invoke-canonical-receiver-offline.ps1'
$fixturePath = Join-Path $root 'carr-library/docs/acceptance/policy-representation-026d/original-before.json'
$output = Join-Path $env:RUNNER_TEMP ('policy-representation-' + $env:GITHUB_RUN_ID + '-' + $env:GITHUB_RUN_ATTEMPT)
if (-not (Test-Path -LiteralPath $output -PathType Container)) { throw 'The fixed output directory is absent.' }
function Hash-Text([string]$Value) {
    $hash = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($hash.ComputeHash([Text.UTF8Encoding]::new($false).GetBytes($Value))).Replace('-','').ToLowerInvariant() }
    finally { $hash.Dispose() }
}
function Read-Exact([string]$Path, [long]$Bytes, [string]$Sha256) {
    $item = Get-Item -LiteralPath $Path
    if ($item.PSIsContainer -or $item.Length -ne $Bytes -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'An exact original source differs.' }
    $bytesNow = [IO.File]::ReadAllBytes($Path)
    $value = [Text.UTF8Encoding]::new($false,$true).GetString($bytesNow)
    if ((Hash-Text $value) -cne $Sha256) { throw 'An original source hash differs.' }
    return $value
}
function Native-Shape($Value) {
    $profiles = @($Value.active_profiles | ForEach-Object { @{name=[string]$_.name; enabled=[string]$_.enabled} })
    $programs = @()
    foreach ($item in @($Value.programs)) {
        $programs += @{
            name=[string]$item.name; program=[string]$item.program; enabled=[string]$item.enabled
            direction=[string]$item.direction; action=[string]$item.action; profile=[string]$item.profile
            remote_address=[string[]]@($item.remote_address); local_address=[string[]]@($item.local_address)
            protocol=[string]$item.protocol; local_port=[string[]]@($item.local_port); remote_port=[string[]]@($item.remote_port)
        }
    }
    return @{firewall_service=[string]$Value.firewall_service;active_profiles=$profiles;programs=$programs}
}
function Item-Types($Items) {
    $all = @($Items)
    if ($all.Count -gt 512) { throw 'A bounded array observation exceeded 512 items.' }
    return @($all | ForEach-Object {
        if ($null -eq $_) { @{type='NULL';text=$null;properties=@()} }
        else {
            @{type=$_.GetType().FullName;text=[string]$_;properties=@($_.PSObject.Properties | ForEach-Object {
                @{name=$_.Name;member=[string]$_.MemberType;type=$_.TypeNameOfValue}
            })}
        }
    })
}
function Shape-Description($Value) {
    return [ordered]@{
        type=$Value.GetType().FullName
        profiles_before=@($Value.active_profiles | ForEach-Object { [string]$_.name })
        profiles_original_sort=@($Value.active_profiles | Sort-Object name | ForEach-Object { [string]$_.name })
        profiles_script_sort=@($Value.active_profiles | Sort-Object { [string]$_.name } | ForEach-Object { [string]$_.name })
        programs_before=@($Value.programs | ForEach-Object { [string]$_.name })
        programs_original_sort=@($Value.programs | Sort-Object name | ForEach-Object { [string]$_.name })
        programs_script_sort=@($Value.programs | Sort-Object { [string]$_.name } | ForEach-Object { [string]$_.name })
        program_types=@($Value.programs | ForEach-Object {
            @{type=$_.GetType().FullName;name=[string]$_.name
              remote_address=Item-Types $_.remote_address;local_address=Item-Types $_.local_address
              local_port=Item-Types $_.local_port;remote_port=Item-Types $_.remote_port}
        })
    }
}
function Snapshot-Live {
    # Read-only observations of existing runner rules; no product or model is launched.
    $profiles = @(Get-NetFirewallProfile -PolicyStore ActiveStore)
    $rules = @(Get-NetFirewallRule -PolicyStore ActiveStore | Sort-Object Name | Select-Object -First 5)
    if ($profiles.Count -ne 3 -or $rules.Count -ne 5) { throw 'The bounded live observation population differs.' }
    $programs = @()
    foreach ($rule in $rules) {
        $application = $rule | Get-NetFirewallApplicationFilter
        $addressFilter = $rule | Get-NetFirewallAddressFilter
        $ports = $rule | Get-NetFirewallPortFilter
        $programs += @{
            name=$rule.Name;program=$application.Program;enabled=[string]$rule.Enabled
            direction=[string]$rule.Direction;action=[string]$rule.Action;profile=[string]$rule.Profile
            remote_address=@($addressFilter.RemoteAddress);local_address=@($addressFilter.LocalAddress)
            protocol=[string]$ports.Protocol;local_port=@($ports.LocalPort);remote_port=@($ports.RemotePort)
        }
    }
    return @{firewall_service=[string](Get-Service MpsSvc).Status
        active_profiles=@($profiles | Sort-Object Name | ForEach-Object { @{name=$_.Name;enabled=[string]$_.Enabled} })
        programs=$programs}
}
$originalPolicy = Read-Exact $policyPath 50320 '6ebf3addc5c102adf0f5f6dd2eb7eb599eccd8da8757002d2868361f05ad0734'
$fixtureRaw = Read-Exact $fixturePath 6325 '5a6a789ecb27102564545daed5dac9c033772e63e880a5311e6520ca18a99d23'
$tokens=$null;$parseErrors=$null
$ast=[Management.Automation.Language.Parser]::ParseInput($originalPolicy,[ref]$tokens,[ref]$parseErrors)
if ($parseErrors.Count -ne 0) { throw 'The exact original policy did not parse.' }
$functions=@($ast.FindAll({param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq 'Normalize-Policy'},$false))
if ($functions.Count -ne 1) { throw 'The exact original normalizer is ambiguous.' }
$normalizer=$functions[0].Extent.Text
if ((Hash-Text $normalizer) -cne '5edd5ddab1e55627100a0345fb2e0744dfb3c9ea5bf3315b3feadb75e3f8b688') { throw 'The original normalizer extent differs.' }
$sortOnly=$normalizer.Replace('Sort-Object name','Sort-Object { [string]$_.name }')
if (($normalizer.Split([string[]]@('Sort-Object name'),[StringSplitOptions]::None).Count-1) -ne 2) { throw 'The sort treatment population differs.' }
$arrayOnly=$normalizer
foreach ($field in @('remote_address','local_address','local_port','remote_port')) {
    $old='@($_.'+$field+' | Sort-Object)'
    if (($arrayOnly.Split([string[]]@($old),[StringSplitOptions]::None).Count-1) -ne 1) { throw 'The array treatment population differs.' }
    $arrayOnly=$arrayOnly.Replace($old,('@($_.'+$field+' | ForEach-Object { [string]$_ } | Sort-Object)'))
}
$combined=$arrayOnly.Replace('Sort-Object name','Sort-Object { [string]$_.name }')
$fixture=($fixtureRaw | ConvertFrom-Json).observed
$fixtureNative=Native-Shape $fixture
$live=Snapshot-Live
$liveDecoded=($live | ConvertTo-Json -Depth 20 | ConvertFrom-Json)
$inputs=[ordered]@{original_fixture_decoded=$fixture;original_fixture_native_shape=$fixtureNative;live_native=$live;live_roundtrip=$liveDecoded}
$record=[ordered]@{
    schema='resonance.policy-representation-observation/1';status='OBSERVED_ONLY'
    source_commit='14003785610c18b625a24cdd12f6ce65115f8159'
    workflow_commit=$env:GITHUB_SHA;run_id=$env:GITHUB_RUN_ID;run_attempt=$env:GITHUB_RUN_ATTEMPT
    label=$Label;powershell=$PSVersionTable.PSVersion.ToString();image_os=$env:ImageOS;image_version=$env:ImageVersion
    original_policy_blob='da5888b461407dd5067939b4b5f49c675f6489a8'
    original_fixture_blob='8db9da33127876a2944406588fc4ab491d70f7fd'
    historical_inner_snapshot='NOT_RETAINED';firewall_mutations=0;models='NONE';native_application='NOT_RUN'
    inputs=[ordered]@{};variants=[ordered]@{}
}
foreach ($key in $inputs.Keys) { $record.inputs[$key]=Shape-Description $inputs[$key] }
$variants=[ordered]@{original=$normalizer;sort_only=$sortOnly;array_string_only=$arrayOnly;sort_and_array_string=$combined}
foreach ($key in $variants.Keys) {
    # Only a checked function definition is evaluated, never the original policy body.
    . ([scriptblock]::Create($variants[$key]))
    $results=[ordered]@{}
    foreach ($inputName in $inputs.Keys) { $results[$inputName]=Normalize-Policy $inputs[$inputName] }
    $record.variants[$key]=[ordered]@{
        source_sha256=Hash-Text $variants[$key]
        fixture_equal=($results.original_fixture_decoded -ceq $results.original_fixture_native_shape)
        live_equal=($results.live_native -ceq $results.live_roundtrip)
        normalized=$results
    }
}
if ((Read-Exact $policyPath 50320 '6ebf3addc5c102adf0f5f6dd2eb7eb599eccd8da8757002d2868361f05ad0734') -cne $originalPolicy -or
    (Read-Exact $fixturePath 6325 '5a6a789ecb27102564545daed5dac9c033772e63e880a5311e6520ca18a99d23') -cne $fixtureRaw) { throw 'An original declaration changed.' }
$raw=($record | ConvertTo-Json -Depth 30 -Compress)
if ([Text.Encoding]::UTF8.GetByteCount($raw) -gt 2097152) { throw 'The complete observation exceeds two MiB.' }
$path=Join-Path $output ($Label+'.json')
$bytes=[Text.UTF8Encoding]::new($false).GetBytes($raw+[char]10)
$stream=[IO.FileStream]::new($path,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::Read)
try { $stream.Write($bytes,0,$bytes.Length);$stream.Flush($true) } finally { $stream.Dispose() }
Write-Output ('POLICY_REPRESENTATION_JSON='+$raw)
