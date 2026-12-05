# Execute the shipped receipt validators only. No driver, endpoint, process or NVDA is started.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$source = Join-Path $PSScriptRoot '../../scripts/prepare_nvda_acceptance.ps1'
$tokens = $null
$parseErrors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile(
    [IO.Path]::GetFullPath($source), [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count -ne 0) { throw 'The actual preparation script has PowerShell parse errors.' }
foreach ($name in @('Get-AdmittedRenderPinCategory', 'Assert-OwnedRenderCapture')) {
    $definitions = @($ast.FindAll({
        param($node)
        $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -ceq $name
    }, $true))
    if ($definitions.Count -ne 1) { throw "Expected one shipped validator: $name" }
    . ([scriptblock]::Create($definitions[0].Extent.Text))
}

function New-SyntheticCase {
    # Literal independent fixtures; these are not evidence of actual MMDevice observation.
    return @'
{
  "audio": {
    "schema": 2,
    "status": "PASS",
    "preparation": "ordinary_signed_vbcable_pack46_win10_x64",
    "device_ids": ["ROOT\\MEDIA\\0000"],
    "files": [{"path": "vbMmeCable64_win10.inf", "bytes": 11361,
      "sha256": "cecf9181b6c85842d707330efc594824a749a1d9e01db46eba0e60e72f0a66ee"}]
  },
  "observation": {
    "schema": 1,
    "status": "PASS",
    "kind": "carr-render-endpoint-inventory",
    "actual_native": "MMDEVICE_TOPOLOGY_OBSERVED",
    "observation_passes": 2,
    "source_script_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "requested_adapter_instance_id": "ROOT\\MEDIA\\0000",
    "required_pin_category": "b961f7fd-8c2d-4378-9da3-5a3a89511b74",
    "default_routing_changed": false,
    "driver_operations": "NOT_RUN",
    "audio_capture": "NOT_RUN",
    "nvda": "NOT_RUN",
    "endpoint_count": 2,
    "endpoints": [
      {"endpoint_id": "opaque/required", "adapter_device_id": "opaque/shared-topology",
       "adapter_instance_id": "ROOT\\MEDIA\\0000", "state": 1, "data_flow": "eRender",
       "connector_count": 1, "adapter_pin_category": "b961f7fd-8c2d-4378-9da3-5a3a89511b74"},
      {"endpoint_id": "opaque/other", "adapter_device_id": "opaque/shared-topology",
       "adapter_instance_id": "ROOT\\MEDIA\\0000", "state": 1, "data_flow": "eRender",
       "connector_count": 1, "adapter_pin_category": "b961f7fd-8c2d-4378-9da3-5a3a89511b75"}
    ],
    "selected_endpoint": {
      "endpoint_id": "opaque/required", "adapter_device_id": "opaque/shared-topology",
      "adapter_instance_id": "ROOT\\MEDIA\\0000", "state": 1, "data_flow": "eRender",
      "connector_count": 1, "adapter_pin_category": "b961f7fd-8c2d-4378-9da3-5a3a89511b74"
    }
  }
}
'@ | ConvertFrom-Json
}

$script:verifiedCases = 0
function Require-Selection([object]$case) {
    $result = Assert-OwnedRenderCapture $case.observation $case.audio ('a' * 64)
    if ($result.schema -ne 2 -or $result.backend -cne 'wasapi-loopback' -or
        $result.endpoint.endpoint_id -cne 'opaque/required' -or
        $result.endpoint.adapter_pin_category -cne 'b961f7fd-8c2d-4378-9da3-5a3a89511b74' -or
        $result.pin_category_contract.inf.bytes -ne 11361 -or
        $result.pin_category_contract.inf.sha256 -cne 'cecf9181b6c85842d707330efc594824a749a1d9e01db46eba0e60e72f0a66ee') {
        throw 'The shipped validator returned the wrong category-bound receipt.'
    }
    $script:verifiedCases += 1
}
function Require-Refusal([string]$name, [scriptblock]$mutation) {
    $case = New-SyntheticCase
    & $mutation $case | Out-Null
    $refused = $false
    try { Assert-OwnedRenderCapture $case.observation $case.audio ('a' * 64) | Out-Null }
    catch { $refused = $true }
    if (-not $refused) { throw "The actual validator admitted invalid synthetic data: $name" }
    $script:verifiedCases += 1
}

Require-Selection (New-SyntheticCase)
$case = New-SyntheticCase
$case.observation.endpoints = @($case.observation.endpoints[1], $case.observation.endpoints[0])
Require-Selection $case
$case = New-SyntheticCase
$case.observation.endpoints = @($case.observation.endpoints[0])
$case.observation.endpoint_count = 1
Require-Selection $case

Require-Refusal 'missing required endpoint' { param($c) $c.observation.endpoints = @($c.observation.endpoints[1]); $c.observation.endpoint_count = 1 }
Require-Refusal 'duplicate required category' { param($c) $c.observation.endpoints[1].adapter_pin_category = $c.observation.endpoints[0].adapter_pin_category }
Require-Refusal 'duplicate other category' { param($c) $c.observation.endpoints += $c.observation.endpoints[1]; $c.observation.endpoint_count = 3 }
Require-Refusal 'same endpoint ID for different categories' { param($c) $c.observation.endpoints[1].endpoint_id = $c.observation.endpoints[0].endpoint_id }
Require-Refusal 'unknown owned pin' { param($c) $c.observation.endpoints[1].adapter_pin_category = '00000000-0000-0000-0000-000000000000' }
Require-Refusal 'missing owned pin property' { param($c) $c.observation.endpoints[1].PSObject.Properties.Remove('adapter_pin_category') }
Require-Refusal 'wrong selected category' { param($c) $c.observation.selected_endpoint = $c.observation.endpoints[1] }
Require-Refusal 'different selected topology' { param($c) $c.observation.selected_endpoint.adapter_device_id = 'foreign/topology' }
Require-Refusal 'different full instance' { param($c) $c.observation.selected_endpoint.adapter_instance_id = 'ROOT\MEDIA\00000' }
Require-Refusal 'friendly name instead of native ID' { param($c) $c.observation.selected_endpoint.endpoint_id = 'CABLE Input' }
Require-Refusal 'inactive owned endpoint' { param($c) $c.observation.endpoints[1].state = 2 }
Require-Refusal 'untyped selected state' { param($c) $c.observation.selected_endpoint.state = $true }
Require-Refusal 'wrong direction' { param($c) $c.observation.endpoints[1].data_flow = 'eCapture' }
Require-Refusal 'multiple connectors' { param($c) $c.observation.endpoints[1].connector_count = 2 }
Require-Refusal 'extra selected field' { param($c) $c.observation.selected_endpoint | Add-Member extra 'ignored' }
Require-Refusal 'wrong requested category' { param($c) $c.observation.required_pin_category = 'b961f7fd-8c2d-4378-9da3-5a3a89511b75' }
Require-Refusal 'missing requested category' { param($c) $c.observation.PSObject.Properties.Remove('required_pin_category') }
Require-Refusal 'wrong source script' { param($c) $c.observation.source_script_sha256 = 'b' * 64 }
Require-Refusal 'one observation only' { param($c) $c.observation.observation_passes = 1 }
Require-Refusal 'default routing mutation' { param($c) $c.observation.default_routing_changed = $true }
Require-Refusal 'missing INF' { param($c) $c.audio.files = @() }
Require-Refusal 'duplicate INF' { param($c) $c.audio.files += $c.audio.files[0] }
Require-Refusal 'different INF hash' { param($c) $c.audio.files[0].sha256 = '0' * 64 }
Require-Refusal 'untyped INF hash' { param($c) $c.audio.files[0].sha256 = @($c.audio.files[0].sha256) }
Require-Refusal 'untyped INF byte count' { param($c) $c.audio.files[0].bytes = $true }
Require-Refusal 'different INF size' { param($c) $c.audio.files[0].bytes = 11362 }
Require-Refusal 'legacy preparation cannot borrow categories' { param($c) $c.audio.schema = 1 }
Require-Refusal 'failed audio preparation' { param($c) $c.audio.status = 'FAIL' }

[ordered]@{ tests = $script:verifiedCases; failures = 0; actual_native = 'NOT_RUN';
    scope = 'Shipped PowerShell receipt validators with synthetic records; no preparation side effects.' } |
    ConvertTo-Json -Compress
