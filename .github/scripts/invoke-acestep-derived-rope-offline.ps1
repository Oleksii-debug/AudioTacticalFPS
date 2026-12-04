param(
    [Parameter(Mandatory=$true)][ValidateSet('imports','derived')][string]$Phase,
    [Parameter(Mandatory=$true)][string]$HostPython,
    [Parameter(Mandatory=$true)][string]$Diagnostic,
    [Parameter(Mandatory=$true)][string]$Product,
    [Parameter(Mandatory=$true)][string]$Work,
    [Parameter(Mandatory=$true)][string]$Companion,
    [Parameter(Mandatory=$true)][string]$Evidence
)
$ErrorActionPreference = 'Stop'
$nativePython = Join-Path $Companion 'runtime/python.exe'
$audio = Join-Path $Work 'audio-runtime'
$programs = @($HostPython, $nativePython, (Join-Path $Companion 'runtime/pythonw.exe'),
    (Join-Path $audio 'ffmpeg.exe'), (Join-Path $audio 'ffprobe.exe'), (Join-Path $audio 'ffplay.exe')) |
    ForEach-Object { (Resolve-Path -LiteralPath $_ -ErrorAction Stop).Path }
if (@($programs | Select-Object -Unique).Count -ne 6) { throw 'Require all six exact original executable paths.' }
if ((Get-Service MpsSvc).Status -ne 'Running') { throw 'Windows Firewall must be running.' }
$originalProfiles = @(Get-NetFirewallProfile -PolicyStore ActiveStore | Sort-Object Name |
    ForEach-Object { @{name=$_.Name; enabled=[string]$_.Enabled} })
if ($originalProfiles.Count -ne 3 -or (($originalProfiles.name | Sort-Object) -join ',') -cne 'Domain,Private,Public' -or
    @($originalProfiles | Where-Object { $_.enabled -cne 'True' }).Count -ne 0) {
    throw 'All three original ActiveStore profiles must already be enabled.'
}
function Observe-ExactDiffusionPolicy {
    if ((Get-Service MpsSvc).Status -ne 'Running') { throw 'Windows Firewall stopped.' }
    $profiles = @(Get-NetFirewallProfile -PolicyStore ActiveStore | Sort-Object Name |
        ForEach-Object { @{name=$_.Name; enabled=[string]$_.Enabled} })
    if (($profiles | ConvertTo-Json -Compress) -cne ($originalProfiles | ConvertTo-Json -Compress)) {
        throw 'The exact original active profile states changed.'
    }
    if ($owned.Count -ne 6) { throw 'The six owned egress rules are incomplete.' }
    $rows = @()
    for ($i=0; $i -lt 6; $i++) {
        $ruleRows = @(Get-NetFirewallRule -PolicyStore ActiveStore -Name $owned[$i] -ErrorAction Stop)
        if ($ruleRows.Count -ne 1) { throw 'An exact owned egress rule is missing or ambiguous.' }
        $rule = $ruleRows[0]
        $application = $rule | Get-NetFirewallApplicationFilter -ErrorAction Stop
        $address = $rule | Get-NetFirewallAddressFilter -ErrorAction Stop
        $port = $rule | Get-NetFirewallPortFilter -ErrorAction Stop
        if ($rule.Enabled -ne 'True' -or $rule.Direction -ne 'Outbound' -or $rule.Action -ne 'Block' -or
            [string]$rule.Profile -cne 'Any' -or $application.Program -ne $programs[$i] -or
            [string]$address.LocalAddress -cne 'Any' -or [string]$address.RemoteAddress -cne 'Any' -or
            [string]$port.Protocol -cne 'Any' -or [string]$port.LocalPort -cne 'Any' -or [string]$port.RemotePort -cne 'Any') {
            throw 'A real OS rule differs from its exact program/protocol/port/address scope.'
        }
        $rows += @{name=$rule.Name; program=$application.Program; enabled=[string]$rule.Enabled;
            direction=[string]$rule.Direction; action=[string]$rule.Action; profile=[string]$rule.Profile;
            local_address=[string]$address.LocalAddress; remote_address=[string]$address.RemoteAddress;
            protocol=[string]$port.Protocol; local_port=[string]$port.LocalPort; remote_port=[string]$port.RemotePort}
    }
    return @{active_profiles=$profiles; service='Running'; programs=$rows}
}
$owned = @()
$before = $null
$after = $null
$primary = $null
$sockets = @()
$cleanupErrors = [System.Collections.Generic.List[string]]::new()
$group = 'Resonance derived-RoPE observation ' + [guid]::NewGuid().ToString('N')
try {
    foreach ($program in $programs) {
        $name = 'resonance-derived-rope-' + [guid]::NewGuid().ToString('N')
        New-NetFirewallRule -Name $name -DisplayName $name -Group $group -Direction Outbound -Program $program -RemoteAddress Any -Action Block -Profile Any -Enabled True -ErrorAction Stop | Out-Null
        $owned += $name
    }
    $before = Observe-ExactDiffusionPolicy
    @{phase=$Phase; status='ENFORCED_BEFORE'; observed=$before} | ConvertTo-Json -Depth 10 |
        Set-Content -LiteralPath (Join-Path $Evidence ($Phase + '-firewall-before.json')) -Encoding utf8NoBOM
    $socket = @'
import json,socket
value=socket.socket()
value.settimeout(3)
try:
    value.connect(("1.1.1.1",443))
except OSError as error:
    result={"external_socket":"DENIED","winerror":getattr(error,"winerror",None),"errno":error.errno}
    print(json.dumps(result))
    if result["winerror"]!=10013:
        raise SystemExit("Require actual Windows access denied, not another network failure.")
else:
    raise SystemExit("The real external socket unexpectedly succeeded.")
finally:
    value.close()
'@
    foreach ($executable in @($HostPython,$nativePython)) {
        $rows = @(& $executable -I -S -B -X utf8 -c $socket 2>&1)
        $code = $LASTEXITCODE
        $rows | Tee-Object (Join-Path $Evidence ($Phase + '-socket-' + $sockets.Count + '.txt'))
        if ($code -ne 0) { throw 'The actual host/native external socket denial failed.' }
        $sockets += @{executable=$executable; result=(($rows -join [Environment]::NewLine) | ConvertFrom-Json)}
    }
    $prepared = Get-Content -LiteralPath (Join-Path $Evidence 'prepare-runtime.json') -Raw | ConvertFrom-Json
    if ($prepared.status -cne 'PREPARED_RUNTIME') { throw 'Require the original sealed runtime preparation.' }
    if ($Phase -eq 'imports') {
        $probe = Join-Path $Diagnostic 'carr-library/scripts/windows_acestep_qualification.py'
        & $nativePython -I -S -B -X utf8 $probe imports --root $Companion --product $Product --preparation-sha256 $prepared.preparation_sha256 --report (Join-Path $Evidence 'native-imports.json') 2>&1 |
            Tee-Object (Join-Path $Evidence 'native-imports.txt')
        if ($LASTEXITCODE -ne 0) { throw 'The unchanged actual44-wheel/native-origin/ten-PCM gate failed.' }
        $sourceCode=@'
import json,pathlib,runpy,sys
runner=pathlib.Path(sys.argv[1]).resolve(strict=True)
package=pathlib.Path(sys.argv[2]).resolve(strict=True)
namespace=runpy.run_path(str(runner))
print(json.dumps({"status":"ORIGINAL_ROPE_SOURCE_MATCH","sources":namespace["source_contract"](package),
                  "model_weights":"NOT_ACQUIRED","model_forward":"NOT_RUN"},sort_keys=True))
'@
        & $nativePython -I -S -B -X utf8 -c $sourceCode (Join-Path $Diagnostic '.github/scripts/observe_acestep_derived_rope.py') (Join-Path $Companion 'runtime/Lib/site-packages') 2>&1 |
            Tee-Object (Join-Path $Evidence 'derived-runtime-source.json')
        if ($LASTEXITCODE -ne 0) { throw 'The actual original default/rotary/loader source must match before weights.' }
        $tensorCode=@'
import pathlib,runpy,sys
package=pathlib.Path(sys.argv[1]).resolve(strict=True)
script=pathlib.Path(sys.argv[2]).resolve(strict=True)
sys.path.insert(0,str(package))
sys.argv=[str(script),"--cpu"]
runpy.run_path(str(script),run_name="__main__")
'@
        & $nativePython -I -S -B -X utf8 -c $tensorCode (Join-Path $Companion 'runtime/Lib/site-packages') (Join-Path $Diagnostic '.github/scripts/test_acestep_derived_rope.py') 2>&1 |
            Tee-Object (Join-Path $Evidence 'derived-tensor-contracts.txt')
        if ($LASTEXITCODE -ne 0) { throw 'All eight actual original-class CPU derived-state contracts are required before weights.' }
    } else {
        $completed = Get-Content -LiteralPath (Join-Path $Evidence 'prepare-complete.json') -Raw | ConvertFrom-Json
        if ($completed.status -cne 'PREPARED') { throw 'Require the unchanged complete sealed model/runtime.' }
        $probe = Join-Path $Diagnostic 'carr-library/scripts/windows_acestep_qualification.py'
        & $HostPython -I -B -X utf8 (Join-Path $Diagnostic '.github/scripts/observe_acestep_derived_rope.py') --qualifier $probe --root $Companion --product $Product --manifest-sha256 $completed.manifest_sha256 --audio $audio --work $Work --evidence $Evidence 2>&1 |
            Tee-Object (Join-Path $Evidence 'derived-rope-controller.txt')
        if ($LASTEXITCODE -ne 0) { throw 'Original initialization or six derived-state proof refused; preserve its first failure.' }
    }
} catch {
    $primary = $_
} finally {
    try {
        $after = Observe-ExactDiffusionPolicy
        if (($before | ConvertTo-Json -Depth 10 -Compress) -cne ($after | ConvertTo-Json -Depth 10 -Compress)) {
            throw 'The exact observed native policy changed during this phase.'
        }
    } catch {
        $cleanupErrors.Add('Post-execution observation: ' + $_.Exception.Message)
    }
    foreach ($name in $owned) {
        try {
            Remove-NetFirewallRule -Name $name -ErrorAction Stop
            foreach ($store in @('ActiveStore','PersistentStore')) {
                if (@(Get-NetFirewallRule -PolicyStore $store -Name $name -ErrorAction SilentlyContinue).Count -ne 0) {
                    throw ('The owned rule remains in ' + $store)
                }
            }
        } catch {
            $cleanupErrors.Add('Owned rule cleanup: ' + $_.Exception.Message)
        }
    }
    try {
        $finalProfiles = @(Get-NetFirewallProfile -PolicyStore ActiveStore | Sort-Object Name |
            ForEach-Object { @{name=$_.Name; enabled=[string]$_.Enabled} })
        if (($finalProfiles | ConvertTo-Json -Compress) -cne ($originalProfiles | ConvertTo-Json -Compress)) {
            throw 'The original profile states changed; none were changed by this diagnostic.'
        }
    } catch {
        $cleanupErrors.Add('Profile verification: ' + $_.Exception.Message)
    }
    @{schema='resonance-derived-rope-egress/1'; phase=$Phase;
        product_sha='763b4589646bb92a1cfdcfecb939874535f32a58';
        status=$(if ($null -eq $primary -and $cleanupErrors.Count -eq 0) { 'ENFORCED_BEFORE_AND_AFTER' } else { 'FAIL' });
        before=$before; after=$after; external_sockets=$sockets;
        primary_error=$(if ($null -eq $primary) {$null} else {[string]$primary});
        cleanup_errors=@($cleanupErrors); original_profiles=$originalProfiles; final_profiles=$finalProfiles;
        owned_rules_removed=($cleanupErrors.Count -eq 0); owned_rule_names=$owned} |
        ConvertTo-Json -Depth 12 | Set-Content -LiteralPath (Join-Path $Evidence ($Phase + '-firewall.json')) -Encoding utf8NoBOM
}
if ($null -ne $primary) { throw $primary }
if ($cleanupErrors.Count -ne 0) { throw ('Required policy/cleanup failed: ' + ($cleanupErrors -join '; ')) }
