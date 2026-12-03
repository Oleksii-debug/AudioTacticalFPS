$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

# Extract only the shipped pure consumer function. Never run the preparer,
# load a driver, edit a profile, or invoke a native API in these source contracts.
$source = Join-Path (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent) 'scripts/prepare_nvda_acceptance.ps1'
$tokens = $null
$errors = $null
$ast = [Management.Automation.Language.Parser]::ParseFile($source, [ref]$tokens, [ref]$errors)
if ($errors.Count -ne 0) { throw ($errors | Out-String) }
$functions = @($ast.FindAll({
    param($node)
    $node -is [Management.Automation.Language.FunctionDefinitionAst] -and
        $node.Name -ceq 'Get-OwnedSpeakerSelection'
}, $true))
if ($functions.Count -ne 1) { throw 'Expected one shipped speaker-selection consumer.' }
. ([scriptblock]::Create($functions[0].Extent.Text))

function Observation {
    $one = [ordered]@{ endpoint_id = 'opaque speaker'; adapter_device_id = 'topology'
        adapter_instance_id = 'ROOT\OWNED\0000'; state = 1; data_flow = 'eRender'; connector_count = 1 }
    $two = [ordered]@{ endpoint_id = 'opaque line'; adapter_device_id = 'topology'
        adapter_instance_id = 'ROOT\OWNED\0000'; state = 1; data_flow = 'eRender'; connector_count = 1 }
    $speaker = [ordered]@{ endpoint = $one; form_factor = @{ vartype = 19; value = 1 }
        jack_subtype = @{ vartype = 31; value = '{DFF21CE1-F70F-11D0-B917-00A0C9223196}' }
        connected_connector_id = 'opaque speaker connector' }
    $line = [ordered]@{ endpoint = $two; form_factor = @{ vartype = 19; value = 2 }
        jack_subtype = @{ vartype = 31; value = '{DFF21FE3-F70F-11D0-B917-00A0C9223196}' }
        connected_connector_id = 'opaque line connector' }
    $value = [ordered]@{ selection_policy = 'owned-speakers-v1'; observation_passes = 2
        endpoints = @($two, $one); selected_endpoint = $one
        selection_observations = @(@($line, $speaker), @($line, $speaker)) }
    # Round-trip makes each observation independent, like the real JSON report.
    return ($value | ConvertTo-Json -Depth 12 | ConvertFrom-Json)
}
function Assert-True([bool]$Value, [string]$Message) {
    if (-not $Value) { throw $Message }
}
function Reject([scriptblock]$Action) {
    $caught = $false
    try { & $Action | Out-Null } catch { $caught = $true }
    Assert-True $caught 'A malformed native observation was admitted.'
}
$script:count = 0
function Contract([string]$Name, [scriptblock]$Action) {
    & $Action
    $script:count++
    Write-Host ('PASS: ' + $Name)
}

Contract 'Typed native speaker selection is independent of list order and labels' {
    $value = Observation
    $selected = Get-OwnedSpeakerSelection $value 'ROOT\OWNED\0000'
    Assert-True ($selected.endpoint_id -ceq 'opaque speaker') 'The ordinary speaker endpoint was not selected.'
    Assert-True ($value.endpoints.Count -eq 2) 'The full native inventory was altered.'
}
Contract 'Missing, unknown and untyped explicit policies fail closed' {
    foreach ($policy in @($null, '', $false, 'default', 'owned-speakers-v2')) {
        $value = Observation
        $value.selection_policy = $policy
        Reject { Get-OwnedSpeakerSelection $value 'ROOT\OWNED\0000' }
    }
    $value = Observation
    $value.PSObject.Properties.Remove('selection_policy')
    Reject { Get-OwnedSpeakerSelection $value 'ROOT\OWNED\0000' }
    $value = Observation
    $value.observation_passes = '2'
    Reject { Get-OwnedSpeakerSelection $value 'ROOT\OWNED\0000' }
}
Contract 'Zero or multiple semantic matches never choose the first endpoint' {
    foreach ($multiple in @($false, $true)) {
        $value = Observation
        foreach ($pass in $value.selection_observations) {
            if ($multiple) {
                $pass[0].form_factor.value = 1
                $pass[0].jack_subtype.value = '{DFF21CE1-F70F-11D0-B917-00A0C9223196}'
            } else {
                $pass[1].form_factor.value = 2
            }
        }
        Reject { Get-OwnedSpeakerSelection $value 'ROOT\OWNED\0000' }
    }
}
Contract 'Wrong native variants, missing rows and foreign adapters are refused' {
    foreach ($mutation in @('factor-type', 'factor-value', 'jack-type', 'jack-value', 'missing', 'duplicate', 'foreign')) {
        $value = Observation
        if ($mutation -ceq 'factor-type') { $value.selection_observations[0][1].form_factor.vartype = '19' }
        elseif ($mutation -ceq 'factor-value') { $value.selection_observations[0][1].form_factor.value = $true }
        elseif ($mutation -ceq 'jack-type') { $value.selection_observations[0][1].jack_subtype.vartype = 19 }
        elseif ($mutation -ceq 'jack-value') { $value.selection_observations[0][1].jack_subtype.value = 'Speakers' }
        elseif ($mutation -ceq 'missing') { $value.selection_observations[0] = @($value.selection_observations[0][0]) }
        elseif ($mutation -ceq 'duplicate') { $value.selection_observations[0][1] = $value.selection_observations[0][0] }
        else { $value.selection_observations[0][1].endpoint.adapter_instance_id = 'ROOT\OTHER\0000' }
        Reject { Get-OwnedSpeakerSelection $value 'ROOT\OWNED\0000' }
    }
    $value = Observation
    Reject { Get-OwnedSpeakerSelection $value 'root\owned\0000' }
}
Contract 'Both complete typed observations and opaque connector identity must remain stable' {
    foreach ($mutation in @('connector', 'form-factor', 'extent')) {
        $value = Observation
        if ($mutation -ceq 'connector') { $value.selection_observations[1][1].connected_connector_id = 'different opaque connector' }
        elseif ($mutation -ceq 'form-factor') { $value.selection_observations[1][0].form_factor.value = 3 }
        else { $value.selection_observations = @($value.selection_observations[0]) }
        Reject { Get-OwnedSpeakerSelection $value 'ROOT\OWNED\0000' }
    }
}
Contract 'The returned native selection must be the independently matched exact endpoint' {
    $value = Observation
    $value.selected_endpoint = $value.endpoints[0]
    Reject { Get-OwnedSpeakerSelection $value 'ROOT\OWNED\0000' }
    $value = Observation
    $value.selection_observations[0][1].endpoint.state = 2
    Reject { Get-OwnedSpeakerSelection $value 'ROOT\OWNED\0000' }
}
if ($script:count -ne 6) { throw 'The exact speaker consumer contract count changed.' }
Write-Host 'PASS: 6 source-only native speaker consumer contracts; native selection/audio/NVDA NOT_RUN.'
