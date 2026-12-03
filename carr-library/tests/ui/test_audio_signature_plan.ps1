param()
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

# Load only the shipped pure planner and bounded stdout encoder, not the
# inspector entry point, downloads, verifier, or host admission checks.
$source = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../scripts/inspect_nvda_audio_signatures.ps1'))
$tokens = $null
$parseErrors = $null
$ast = [Management.Automation.Language.Parser]::ParseFile(
    $source, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count -ne 0) { throw ($parseErrors | Out-String) }
foreach ($functionName in @('Get-InspectionPlan', 'Write-InspectionJson')) {
    $definitions = @($ast.FindAll({
        param($node)
        $node -is [Management.Automation.Language.FunctionDefinitionAst] -and
            $node.Name -ceq $functionName
    }, $true))
    if ($definitions.Count -ne 1) { throw "Expected exactly one shipped $functionName function." }
    . ([scriptblock]::Create($definitions[0].Extent.Text))
}
function Assert-True([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
}
function Assert-Equal([object]$Expected, [object]$Actual, [string]$Message) {
    if ($Expected -cne $Actual) {
        throw ($Message + ': expected ' + $Expected + ', observed ' + $Actual)
    }
}
function New-InventoryFile([string]$Directory, [string]$Name) {
    return [pscustomobject]@{
        FullName = $Directory + '\' + $Name
        DirectoryName = $Directory
        Extension = [IO.Path]::GetExtension($Name)
    }
}
[int]$script:passed = 0
function Invoke-Contract([string]$Name, [scriptblock]$Body) {
    & $Body
    $script:passed += 1
    Write-Output ('PASS: ' + $Name)
}

Invoke-Contract 'Original Scream standalone and explicit catalog comparisons remain exact' {
    $plan = Get-InspectionPlan -Inventory @(
        (New-InventoryFile 'C:\owned\scream' 'Scream.inf')
        (New-InventoryFile 'C:\owned\scream' 'Scream.sys')
        (New-InventoryFile 'C:\owned\scream' 'scream.cat')
    )
    Assert-Equal 4 $plan.checks.Count 'Original comparison count'
    $actual = @($plan.checks | ForEach-Object {
        $_.file + '|' + $(if ($null -eq $_.catalog) { '<standalone>' } else { $_.catalog })
    })
    $expected = @(
        'C:\owned\scream\Scream.sys|<standalone>'
        'C:\owned\scream\scream.cat|<standalone>'
        'C:\owned\scream\Scream.inf|C:\owned\scream\scream.cat'
        'C:\owned\scream\Scream.sys|C:\owned\scream\scream.cat'
    )
    Assert-Equal ($expected -join "`n") ($actual -join "`n") 'Exact existing plan'
}
Invoke-Contract 'The actual 34-file Scream and Pack46 inventory preserves all 157 checks' {
    # Filenames observed in original artifact 15695890368; no downloaded file is executed.
    $inventory = @(
        (New-InventoryFile 'C:\owned\scream' 'scream.cat')
        (New-InventoryFile 'C:\owned\scream' 'Scream.inf')
        (New-InventoryFile 'C:\owned\scream' 'Scream.sys')
        (New-InventoryFile 'C:\owned\vbcable46' 'pin_in.ico')
        (New-InventoryFile 'C:\owned\vbcable46' 'pin_out.ico')
        (New-InventoryFile 'C:\owned\vbcable46' 'readme.txt')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbaudio_cable_2003.cat')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbaudio_cable_2003.sys')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbaudio_cable_vista.cat')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbaudio_cable_vista.sys')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbaudio_cable_win7.cat')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbaudio_cable_win7.sys')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbaudio_cable_xp.cat')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbaudio_cable_xp.sys')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbaudio_cable64_2003.cat')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbaudio_cable64_2003.sys')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbaudio_cable64_vista.cat')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbaudio_cable64_vista.sys')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbaudio_cable64_win10.cat')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbaudio_cable64_win10.sys')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbaudio_cable64_win7.cat')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbaudio_cable64_win7.sys')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbaudio_cable64arm_win10.sys')
        (New-InventoryFile 'C:\owned\vbcable46' 'VBCABLE_ControlPanel.exe')
        (New-InventoryFile 'C:\owned\vbcable46' 'VBCABLE_Setup_x64.exe')
        (New-InventoryFile 'C:\owned\vbcable46' 'VBCABLE_Setup.exe')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbMmeCable_2003.inf')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbMmeCable_vista.inf')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbMmeCable_win7.inf')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbMmeCable_xp.inf')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbMmeCable64_2003.inf')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbMmeCable64_vista.inf')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbMmeCable64_win10.inf')
        (New-InventoryFile 'C:\owned\vbcable46' 'vbMmeCable64_win7.inf')
    )
    $plan = Get-InspectionPlan -Inventory $inventory
    Assert-Equal 34 $inventory.Count 'Observed package inventory count'
    Assert-Equal 157 $plan.checks.Count 'Every original comparison survives the old 100-check ceiling'
    $identities = @($plan.checks | ForEach-Object { $_.file + '|' + $_.catalog } | Sort-Object -Unique)
    Assert-Equal 157 $identities.Count 'No duplicate or dropped comparison'
    Assert-Equal 19 (@($plan.checks | Where-Object { $null -eq $_.catalog }).Count) 'Observed standalone checks'
    Assert-Equal 138 (@($plan.checks | Where-Object { $null -ne $_.catalog }).Count) 'Observed catalog member checks'
    Assert-Equal 4 (@($plan.checks | Where-Object { $_.file.StartsWith('C:\owned\scream\') }).Count) 'Original package retained'
}
Invoke-Contract 'The admitted worst-case 80-file plan is finite and complete' {
    $inventory = @(
        foreach ($index in 1..40) { New-InventoryFile 'C:\owned\maximum' ("catalog$index.cat") }
        foreach ($index in 1..40) { New-InventoryFile 'C:\owned\maximum' ("driver$index.sys") }
    )
    $plan = Get-InspectionPlan -Inventory $inventory
    Assert-Equal 80 $plan.maximum_file_count 'File admission is unchanged'
    Assert-Equal 1680 $plan.maximum_check_count 'Derived finite comparison ceiling'
    Assert-Equal 1680 $plan.checks.Count 'Every permitted boundary comparison'
    Assert-Equal 80 (@($plan.checks | Where-Object { $null -eq $_.catalog }).Count) 'Standalone checks retained'
    Assert-Equal 1600 (@($plan.checks | Where-Object { $null -ne $_.catalog }).Count) 'Catalog checks retained'
}
Invoke-Contract 'Inventory beyond 80 files is refused before producing a plan' {
    $inventory = @(foreach ($index in 1..81) {
        New-InventoryFile 'C:\owned\oversize' ("notes$index.txt")
    })
    $observed = [Collections.Generic.List[object]]::new()
    $rejected = $false
    try {
        Get-InspectionPlan -Inventory $inventory | ForEach-Object { $observed.Add($_) }
    } catch {
        Assert-Equal 'Unexpected extracted file count.' $_.Exception.Message 'Correct admission failure'
        $rejected = $true
    }
    Assert-True $rejected 'Oversize inventory was accepted'
    Assert-Equal 0 $observed.Count 'No partial plan may escape'
}
Invoke-Contract 'Catalog comparisons never cross distinct package directories' {
    $plan = Get-InspectionPlan -Inventory @(
        (New-InventoryFile 'C:\owned\first' 'driver.sys')
        (New-InventoryFile 'C:\owned\first' 'driver.cat')
        (New-InventoryFile 'C:\owned\second' 'driver.sys')
        (New-InventoryFile 'C:\owned\second' 'driver.cat')
    )
    Assert-Equal 6 $plan.checks.Count 'Independent package count'
    $pairs = @($plan.checks | Where-Object { $null -ne $_.catalog })
    Assert-Equal 2 $pairs.Count 'One local member per catalog'
    Assert-Equal 'C:\owned\first\driver.cat' $pairs[0].catalog 'First exact catalog'
    Assert-Equal 'C:\owned\first\driver.sys' $pairs[0].file 'First exact member'
    Assert-Equal 'C:\owned\second\driver.cat' $pairs[1].catalog 'Second exact catalog'
    Assert-Equal 'C:\owned\second\driver.sys' $pairs[1].file 'Second exact member'
}
Invoke-Contract 'Downloaded executables and non-driver files never become kernel verifier inputs' {
    $plan = Get-InspectionPlan -Inventory @(
        (New-InventoryFile 'C:\owned\mixed' 'setup.exe')
        (New-InventoryFile 'C:\owned\mixed' 'control.dll')
        (New-InventoryFile 'C:\owned\mixed' 'readme.txt')
        (New-InventoryFile 'C:\owned\mixed' 'driver.inf')
        (New-InventoryFile 'C:\owned\mixed' 'driver.cat')
    )
    Assert-Equal 2 $plan.checks.Count 'Only catalog and its INF member are checked'
    Assert-Equal 'C:\owned\mixed\driver.cat' $plan.checks[0].file 'Standalone catalog'
    Assert-Equal 'C:\owned\mixed\driver.inf' $plan.checks[1].file 'Explicit catalog member'
}
Invoke-Contract 'Compact stdout records retain literal Unicode and exact negative verifier exit' {
    $literal = 'Український Prameň & AT&T'
    $records = @(Write-InspectionJson 'INSPECTION_KERNEL_RESULT' ([ordered]@{
        file = $literal; catalog = $null; exit_code = 1; status = 'OBSERVED'
    }))
    Assert-Equal 1 $records.Count 'Single complete JSON record'
    $prefix = 'INSPECTION_KERNEL_RESULT '
    Assert-True ($records[0].StartsWith($prefix)) 'Missing observation prefix'
    $decoded = $records[0].Substring($prefix.Length) | ConvertFrom-Json
    Assert-Equal $literal $decoded.file 'Literal metadata'
    Assert-Equal 1 $decoded.exit_code 'A failed verification stays failed'
    Assert-True ($null -eq $decoded.catalog) 'Null standalone catalog changed'
}
Invoke-Contract 'Stdout bound counts actual UTF-8 bytes and emits no partial oversized record' {
    $value = [string]::new([char]0x0416, 9000)
    $observed = [Collections.Generic.List[object]]::new()
    $rejected = $false
    try {
        Write-InspectionJson 'INSPECTION_FILE' ([ordered]@{ path = $value }) |
            ForEach-Object { $observed.Add($_) }
    } catch {
        Assert-Equal 'An inspection stdout record exceeds its 16 KiB bound.' $_.Exception.Message 'Correct byte-bound failure'
        $rejected = $true
    }
    Assert-True $rejected 'An oversized UTF-8 record was accepted'
    Assert-Equal 0 $observed.Count 'An oversized record leaked partial stdout'
}
if ($script:passed -ne 8) { throw 'Every source contract must execute.' }
Write-Output (([ordered]@{
    schema = 1; status = 'PASS'; source_contracts = $script:passed
    inspector_sha256 = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash.ToLowerInvariant()
    downloaded_code_execution = 'NOT_RUN'; native_kernel_verification = 'NOT_RUN'
    driver_installation = 'NOT_RUN'; nvda_execution = 'NOT_RUN'
} | ConvertTo-Json -Compress))
