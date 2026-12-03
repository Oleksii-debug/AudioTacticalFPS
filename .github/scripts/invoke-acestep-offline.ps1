param(
    [Parameter(Mandatory=$true)][ValidateSet('imports','render')][string]$Phase,
    [Parameter(Mandatory=$true)][string]$HostPython,
    [Parameter(Mandatory=$true)][string]$Diagnostic,
    [Parameter(Mandatory=$true)][string]$Product,
    [Parameter(Mandatory=$true)][string]$Work,
    [Parameter(Mandatory=$true)][string]$Companion,
    [Parameter(Mandatory=$true)][string]$Evidence
)
$ErrorActionPreference = 'Stop'
$nativePython = Join-Path $Companion 'runtime/python.exe'
$probe = Join-Path $Diagnostic 'carr-library/scripts/windows_acestep_qualification.py'
$audio = Join-Path $Work 'audio-runtime'
$programs = @($HostPython, $nativePython, (Join-Path $Companion 'runtime/pythonw.exe'),
    (Join-Path $audio 'ffmpeg.exe'), (Join-Path $audio 'ffprobe.exe'), (Join-Path $audio 'ffplay.exe')) |
    ForEach-Object { (Resolve-Path -LiteralPath $_ -ErrorAction Stop).Path } | Select-Object -Unique
if ((Get-Service MpsSvc).Status -ne 'Running') { throw 'Windows Firewall must be running.' }
$profiles = @(Get-NetFirewallProfile -PolicyStore ActiveStore)
if ($profiles.Count -ne 3 -or @($profiles | Where-Object { $_.Enabled -ne 'True' }).Count -ne 0) {
    throw 'Every active Windows Firewall profile must be enabled.'
}
$group = 'Resonance ACE ' + [guid]::NewGuid().ToString('N')
$owned = @()
$rows = @()
try {
    foreach ($program in $programs) {
        $name = 'Resonance-ACE-' + [guid]::NewGuid().ToString('N')
        New-NetFirewallRule -Name $name -DisplayName $name -Group $group -Direction Outbound -Program $program -Action Block -Profile Any -Enabled True | Out-Null
        $owned += $name
        $rule = Get-NetFirewallRule -PolicyStore ActiveStore -Name $name -ErrorAction Stop
        $application = $rule | Get-NetFirewallApplicationFilter -ErrorAction Stop
        if ($rule.Enabled -ne 'True' -or $rule.Direction -ne 'Outbound' -or $rule.Action -ne 'Block' -or $application.Program -ne $program) {
            throw 'The actual outbound rule differs from its required program.'
        }
        $rows += @{ program=$program; enabled=[string]$rule.Enabled; direction=[string]$rule.Direction; action=[string]$rule.Action }
    }
    # No Python audit replacement: this is a real native socket under the OS rule.
    $socketCode = @'
import json, socket
value = socket.socket()
value.settimeout(3)
try:
    value.connect(("1.1.1.1", 443))
except OSError as error:
    print(json.dumps({"external_socket": "DENIED", "errno": error.errno, "winerror": getattr(error, "winerror", None)}))
else:
    raise SystemExit("An external socket succeeded despite the required firewall.")
finally:
    value.close()
'@
    & $nativePython -I -S -B -X utf8 -c $socketCode 2>&1 | Tee-Object (Join-Path $Evidence ($Phase + '-socket.txt'))
    if ($LASTEXITCODE -ne 0) { throw 'The actual external-socket denial check failed.' }
    $receipt = @{
        schema='resonance-acestep-native-egress/1'; phase=$Phase
        product_sha='0eb9fa05721885e83b79dd007ed70ddc49909e71'
        status='ENFORCED'; active_profiles=$profiles.Name; programs=$rows; actual_external_socket='DENIED'
    }
    $receipt | ConvertTo-Json -Depth 8 | Set-Content -Encoding utf8 (Join-Path $Evidence ($Phase + '-firewall.json'))
    if ($Phase -eq 'imports') {
        $prepared = Get-Content (Join-Path $Evidence 'prepare-runtime.json') -Raw | ConvertFrom-Json
        if ($prepared.status -ne 'PREPARED_RUNTIME') { throw 'Native import requires actual prepared runtime.' }
        & $nativePython -I -S -B -X utf8 $probe imports --root $Companion --product $Product --preparation-sha256 $prepared.preparation_sha256 --report (Join-Path $Evidence 'native-imports.json') 2>&1 | Tee-Object (Join-Path $Evidence 'native-imports.txt')
        if ($LASTEXITCODE -ne 0) { throw 'The unchanged native import and PCM qualification failed.' }
        & $nativePython -I -S -B -X utf8 (Join-Path $Diagnostic '.github/scripts/observe_acestep_latents.py') --tensor-selftest --package-dir (Join-Path $Companion 'runtime/Lib/site-packages') 2>&1 | Tee-Object (Join-Path $Evidence 'tensor-contracts.txt')
    } else {
        $prepared = Get-Content (Join-Path $Evidence 'prepare-complete.json') -Raw | ConvertFrom-Json
        if ($prepared.status -ne 'PREPARED') { throw 'Inference requires a complete sealed runtime.' }
        & $HostPython -I -B -X utf8 (Join-Path $Diagnostic '.github/scripts/observe_acestep_latents.py') --qualifier $probe --signals (Join-Path $Evidence 'signal-stages.json') --latents (Join-Path $Evidence 'latent-stages.json') -- render --root $Companion --product $Product --manifest-sha256 $prepared.manifest_sha256 --audio $audio --output (Join-Path $Work 'actual-audio/ten-seconds.wav') --report (Join-Path $Evidence 'actual-inference.json') 2>&1 | Tee-Object (Join-Path $Evidence 'actual-inference.txt')
    }
    if ($LASTEXITCODE -ne 0) { throw ('Actual ACE ' + $Phase + ' qualification failed.') }
} finally {
    foreach ($name in $owned) {
        Remove-NetFirewallRule -Name $name -ErrorAction Stop
    }
}
