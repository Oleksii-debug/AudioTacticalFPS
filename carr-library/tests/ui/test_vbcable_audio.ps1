param()
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

# Execute the shipped producer and cleanup orchestration with native boundaries
# stubbed. No downloaded executable, driver, trust store or device is touched.
$helper = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../scripts/vbcable_audio.ps1'))
$preparer = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../scripts/prepare_nvda_acceptance.ps1'))
foreach ($source in @($helper, $preparer)) {
    $tokens = $null; $errors = $null
    $null = [Management.Automation.Language.Parser]::ParseFile($source, [ref]$tokens, [ref]$errors)
    if ($errors.Count -ne 0) { throw ($errors | Out-String) }
}
. $helper
$script:realExpand = (Get-Command Expand-VbCableArchive).ScriptBlock
$script:realPackageEvidence = (Get-Command Get-VbCablePackageEvidence).ScriptBlock
$script:realOwnership = (Get-Command Get-VbCableOwnership).ScriptBlock
function Assert-True([bool]$Condition, [string]$Message) { if (-not $Condition) { throw $Message } }
function Assert-Equal($Expected, $Actual, [string]$Message) {
    if ($Expected -cne $Actual) { throw ($Message + ': expected ' + $Expected + ', observed ' + $Actual) }
}
function Assert-Throws([scriptblock]$Body, [string]$Message) {
    $failed = $false
    try { & $Body | Out-Null } catch { $failed = $true }
    Assert-True $failed $Message
}
$script:passed = 0
function Invoke-Contract([string]$Name, [scriptblock]$Body) {
    & $Body
    $script:passed += 1
    Write-Output ('PASS: ' + $Name)
}
function Copy-TestObject($Value) { ConvertFrom-Json -InputObject (ConvertTo-Json -InputObject $Value -Depth 20) }
$script:sourceText = '[SourceDisksFiles]' + [Environment]::NewLine +
    'vbaudio_cable64_win10.sys=222' + [Environment]::NewLine +
    'vbaudio_cable64arm_win10.sys=222' + [Environment]::NewLine + '[Manufacturer]'
$script:temporary = Join-Path ([IO.Path]::GetTempPath()) ('carr-vbcable-contract-' + [Guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $script:temporary
$oldEnvironment = @{}
foreach ($key in @('GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT', 'GITHUB_SHA', 'SystemRoot')) {
    $oldEnvironment[$key] = [Environment]::GetEnvironmentVariable($key)
}
$env:GITHUB_RUN_ID = 'synthetic-contract-run'
$env:GITHUB_RUN_ATTEMPT = '1'
$env:GITHUB_SHA = '1111111111111111111111111111111111111111'
$env:SystemRoot = Join-Path $script:temporary 'Windows-fixture'

# The following functions are the explicit native/download/process boundaries.
# File creation, hash checks, file handles, plan construction, ordering,
# current-run absence checks and cleanup comparison remain shipped code.
# Fake registry handles exercise the real bounded formatter and disposal path.
# The sole native open boundary is replaced before any cleanup diagnostic runs.
function New-TestServiceResidueKey {
    param($Rows = [ordered]@{}, [string[]]$Subkeys = @())
    $key = [pscustomobject]@{ Rows = $Rows; Children = $Subkeys
        ValueCount = $Rows.Count; SubKeyCount = $Subkeys.Count; Disposed = $false
        Calls = [Collections.Generic.List[string]]::new() }
    $key | Add-Member -MemberType ScriptMethod -Name GetValueNames -Value {
        $this.Calls.Add('GetValueNames')
        @($this.Rows.Keys)
    }
    $key | Add-Member -MemberType ScriptMethod -Name GetValueKind -Value {
        param([string]$Name)
        $this.Calls.Add('GetValueKind:' + $Name)
        [Microsoft.Win32.RegistryValueKind]([string]$this.Rows[$Name].kind)
    }
    $key | Add-Member -MemberType ScriptMethod -Name GetValue -Value {
        param([string]$Name, $Default, $Options)
        Assert-Equal ([Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames) $Options 'Service values are never expanded'
        $this.Calls.Add('GetValue:' + $Name)
        $value = $this.Rows[$Name].value
        if ($value -is [array]) { return ,$value }
        $value
    }
    $key | Add-Member -MemberType ScriptMethod -Name GetSubKeyNames -Value {
        $this.Calls.Add('GetSubKeyNames')
        @($this.Children)
    }
    $key | Add-Member -MemberType ScriptMethod -Name OpenSubKey -Value {
        throw 'A diagnostic must never open a child of the exact service key.'
    }
    $key | Add-Member -MemberType ScriptMethod -Name Dispose -Value { $this.Disposed = $true }
    $key
}
function Open-VbCableServiceResidueKey {
    if ($null -ne $script:serviceResidueReadError) {
        throw [IO.IOException]::new($script:serviceResidueReadError)
    }
    if ($script:deleted -and $script:cleanupNow -ge $script:serviceResidueUntil) { return $null }
    $script:serviceResidueKey
}
function Reset-Scenario {
    $script:work = Join-Path $script:temporary ([Guid]::NewGuid().ToString('N'))
    $null = New-Item -ItemType Directory -Path $script:work
    $script:inventoryCalls = 0; $script:preexistingAt = 0; $script:failKernelAt = -1
    $script:kernelCalls = 0; $script:installed = $false; $script:copyCalls = 0
    $script:foreignUse = $false; $script:removed = $false; $script:deleted = $false
    $script:driverPackage = $null
    $script:serviceResidueKey = New-TestServiceResidueKey
    $script:serviceResidueReadError = $null
    $script:cleanupNow = 0.0; $script:serviceResidueUntil = 0.0; $script:softwareResidueUntil = 0.0
    $script:saved = $null; $script:commands = [Collections.Generic.List[object]]::new()
    $script:owner = [ordered]@{
        schema = 1; device_id = 'ROOT\MEDIA\0001'; hardware_ids = @('VBAudioVACWDM')
        service = 'VBAudioVACMME'; class_guid = '{4d36e96c-e325-11ce-bfc1-08002be10318}'
        driver_key = '{4d36e96c-e325-11ce-bfc1-08002be10318}\0004'; driver_version = '3.5.2.0'
        service_image_raw = '\SystemRoot\System32\DriverStore\FileRepository\owned\vbaudio_cable64_win10.sys'
        service_image = 'C:\Windows\System32\DriverStore\FileRepository\owned\vbaudio_cable64_win10.sys'
        service_type = 1; service_start = 3; service_error_control = 1
        package = [ordered]@{ published_inf = 'oem42.inf'; provider = 'VB-Audio Software'; version = '3.5.2.0'
            original_inf = 'C:\Windows\System32\DriverStore\FileRepository\owned\vbMmeCable64_win10.inf'
            published_file = [ordered]@{ path = 'C:\Windows\INF\oem42.inf'; bytes = 3; sha256 = ('a' * 64) }
            files = @([ordered]@{ name = 'vbaudio_cable64_win10.sys'; file = [ordered]@{ path = 'owned.sys'; bytes = 4; sha256 = ('b' * 64) } }) }
        device_status = [ordered]@{ PNPDeviceID = 'ROOT\MEDIA\0001'; ConfigManagerErrorCode = 0 }
        driver_state = 'Running'
    }
    $script:payloads = [ordered]@{
        'vbMmeCable64_win10.inf' = [Text.Encoding]::UTF8.GetBytes($script:sourceText)
        'vbaudio_cable64_win10.cat' = [Text.Encoding]::UTF8.GetBytes('unexecuted catalog fixture')
        'vbaudio_cable64_win10.sys' = [Text.Encoding]::UTF8.GetBytes('unexecuted x64 fixture')
        'vbaudio_cable64arm_win10.sys' = [Text.Encoding]::UTF8.GetBytes('unexecuted ARM64 fixture')
        'readme.txt' = [Text.Encoding]::UTF8.GetBytes('retained license fixture')
    }
}
function Save-AudioReceipt($Receipt) { $script:saved = Copy-TestObject $Receipt }
function Get-VbCableInventory {
    $script:inventoryCalls += 1
    [ordered]@{ devices = @(); packages = @(); all_device_ids = @('ROOT\EXISTING\0000')
        service_present = ($script:preexistingAt -eq $script:inventoryCalls) }
}
function Get-VbCablePins {
    $values = [ordered]@{}
    foreach ($name in $script:payloads.Keys) {
        $bytes = $script:payloads[$name]
        $values[$name] = @($bytes.Length, [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)).ToLowerInvariant())
    }
    $values
}
function Receive-VbCableArchive([string]$Destination) {
    [IO.File]::WriteAllBytes($Destination, [Text.Encoding]::UTF8.GetBytes('not a native archive; owned orchestration fixture'))
    [ordered]@{ source = 'synthetic-download-boundary'; file = (Get-VbCableFile $Destination) }
}
function Expand-VbCableArchive([string]$Archive, [string]$Destination) {
    $null = New-Item -ItemType Directory -Path $Destination
    foreach ($name in $script:payloads.Keys) {
        [IO.File]::WriteAllBytes((Join-Path $Destination $name), $script:payloads[$name])
        $file = Get-VbCableFile (Join-Path $Destination $name)
        [ordered]@{ name = $name; bytes = $file.bytes; sha256 = $file.sha256 }
    }
}
function Get-AuthenticodeSignature([string]$LiteralPath) {
    [pscustomobject]@{ Status = [Management.Automation.SignatureStatus]::Valid
        SignatureType = 'Authenticode'; SignerCertificate = [pscustomobject]@{ Subject = 'Synthetic boundary'; Thumbprint = ('d' * 40) } }
}
function Open-VbCableSignTool {
    $path = Join-Path $script:work 'never-executed-signtool.exe'
    [IO.File]::WriteAllBytes($path, [Text.Encoding]::UTF8.GetBytes('unexecuted tool fixture'))
    [pscustomobject]@{ Stream = [IO.File]::OpenRead($path); Observation = (Get-VbCableFile $path) }
}
function Copy-InstalledWdkDevCon([string]$Destination) {
    $script:copyCalls += 1
    [IO.File]::WriteAllBytes($Destination, [Text.Encoding]::UTF8.GetBytes('unexecuted devcon fixture'))
    [ordered]@{ schema = 1; source = (Get-VbCableFile $Destination); copied = (Get-VbCableFile $Destination); used = $null }
}
function Open-QualifiedDevCon([string]$Path) {
    [pscustomobject]@{ Stream = [IO.File]::OpenRead($Path); Observation = (Get-VbCableFile $Path) }
}
function Assert-DevConCopyIdentity($Expected, $Observed) {
    Assert-Equal $Expected.sha256 $Observed.sha256 'Synthetic native-tool boundary identity'
}
function Start-Service([string]$Name) {
    Assert-True ($Name -in @('AudioEndpointBuilder', 'Audiosrv')) 'Unexpected service mutation'
}
function Invoke-VbCableProcess([string]$Executable, [string[]]$Arguments, [string]$LogPath, [int]$Seconds = 30) {
    $script:commands.Add([ordered]@{ executable = $Executable; arguments = $Arguments; seconds = $Seconds })
    $code = 0
    if ($Arguments[0] -ceq 'verify') {
        $index = $script:kernelCalls
        $script:kernelCalls += 1
        $exclusive = $null
        $blocked = $false
        try { $exclusive = [IO.File]::Open($Arguments[-1], [IO.FileMode]::Open, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None) }
        catch [IO.IOException] { $blocked = $true }
        finally { if ($null -ne $exclusive) { $exclusive.Dispose() } }
        Assert-True $blocked 'The actual verified member must remain locked against replacement'
        if ($script:failKernelAt -eq $index) { $code = 1 }
    } elseif ($Arguments[0] -ceq 'install') { $script:installed = $true }
    elseif ($Arguments[0] -ceq '/remove-device') { $script:removed = $true }
    elseif ($Arguments[0] -ceq '/delete-driver') { $script:deleted = $true }
    else { throw 'Unexpected native command in source contract.' }
    [IO.File]::WriteAllText($LogPath, 'synthetic process output')
    [IO.File]::WriteAllText($LogPath + '.stderr', '')
    [ordered]@{ exit_code = $code; stdout = (Get-VbCableFile $LogPath); stderr = (Get-VbCableFile ($LogPath + '.stderr')) }
}
function Get-CimInstance([string]$ClassName, [string]$Filter) {
    if ($ClassName -ceq 'Win32_PnPEntity' -and $script:installed -and -not $script:removed) {
        [pscustomobject]@{ PNPDeviceID = $script:owner.device_id; ConfigManagerErrorCode = 0; Service = 'VBAudioVACMME' }
    }
}
function Get-VbCableOwnership([string]$DeviceId, [switch]$AllowUnhealthy) {
    Assert-Equal $script:owner.device_id $DeviceId 'Exact owned native device'
    Copy-TestObject $script:owner
}
function Assert-VbCableExclusivePackage([string]$Inf, [string]$DeviceId) {
    Assert-Equal 'oem42.inf' $Inf 'Exact owned OEM package'
    Assert-Equal 'ROOT\MEDIA\0001' $DeviceId 'Exact owned device'
    if ($script:foreignUse) { throw 'Another native device uses the package.' }
}
function Get-VbCablePackageEvidence([string]$PublishedInf) {
    Assert-Equal 'oem42.inf' $PublishedInf 'Exact owned package readback'
    Copy-TestObject $script:owner.package
}
function Get-WindowsDriver([switch]$Online) {
    if (-not $script:deleted) {
        if ($null -ne $script:driverPackage) { $script:driverPackage }
        else { [pscustomobject]@{ Driver = 'oem42.inf'; OriginalFileName = 'synthetic-owned-package.inf' } }
    }
}
function New-InstalledPackageScenario {
    Reset-Scenario
    $leaf = 'vbmmecable64_win10.inf_amd64_' + [Guid]::NewGuid().ToString('N').Substring(0, 16)
    $directory = Join-Path $env:SystemRoot ('System32\DriverStore\FileRepository\' + $leaf)
    $null = [IO.Directory]::CreateDirectory($directory)
    foreach ($name in @('vbMmeCable64_win10.inf', 'vbaudio_cable64_win10.cat', 'vbaudio_cable64_win10.sys')) {
        [IO.File]::WriteAllBytes((Join-Path $directory $name), $script:payloads[$name])
    }
    $publishedDirectory = Join-Path $env:SystemRoot 'INF'
    $null = [IO.Directory]::CreateDirectory($publishedDirectory)
    [IO.File]::WriteAllBytes((Join-Path $publishedDirectory 'oem42.inf'), $script:payloads['vbMmeCable64_win10.inf'])
    $script:driverPackage = [pscustomobject]@{
        Driver = 'oem42.inf'; ProviderName = 'VB-Audio Software'; ClassName = 'MEDIA'
        Version = '3.5.2.0'; Inbox = $false
        OriginalFileName = (Join-Path $directory 'vbMmeCable64_win10.inf')
    }
    $directory
}
# Exercise the shipped complete ownership observer. Only native CIM, PnP and
# registry metadata are supplied by this synthetic fixture; actual file guards,
# package content hashes and image-path admission remain the original code.
function Invoke-InstalledImageOwnership([string]$Directory, [string]$SystemDriverImage) {
    $serviceImage = Join-Path $Directory 'vbaudio_cable64_win10.sys'
    function Get-CimInstance([string]$ClassName, [string]$Filter) {
        if ($ClassName -ceq 'Win32_PnPEntity') {
            [pscustomobject]@{ PNPDeviceID = $script:owner.device_id; ConfigManagerErrorCode = 0; Service = 'VBAudioVACMME' }
        } elseif ($ClassName -ceq 'Win32_SystemDriver') {
            Assert-Equal "Name = 'VBAudioVACMME'" $Filter 'Exact native service query'
            [pscustomobject]@{ PathName = $SystemDriverImage; State = 'Running' }
        } else { throw 'Unexpected synthetic native inventory query.' }
    }
    function Get-VbCableDeviceProperty([string]$DeviceId, [string]$Key) {
        Assert-Equal $script:owner.device_id $DeviceId 'Exact native property owner'
        switch -CaseSensitive ($Key) {
            'DEVPKEY_Device_HardwareIds' { return @('VBAudioVACWDM') }
            'DEVPKEY_Device_Service' { return 'VBAudioVACMME' }
            'DEVPKEY_Device_ClassGuid' { return '{4d36e96c-e325-11ce-bfc1-08002be10318}' }
            'DEVPKEY_Device_Driver' { return '{4d36e96c-e325-11ce-bfc1-08002be10318}\0004' }
            'DEVPKEY_Device_DriverInfPath' { return 'oem42.inf' }
            'DEVPKEY_Device_DriverVersion' { return '3.5.2.0' }
            default { throw 'Unexpected synthetic native property.' }
        }
    }
    function Get-ItemProperty([string]$LiteralPath) {
        if ($LiteralPath -ceq 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e96c-e325-11ce-bfc1-08002be10318}\0004') {
            return [pscustomobject]@{ InfPath = 'oem42.inf'; DriverVersion = '3.5.2.0'; Driver = 'vbaudio_cable64_win10.sys' }
        }
        if ($LiteralPath -ceq 'HKLM:\SYSTEM\CurrentControlSet\Services\VBAudioVACMME') {
            return [pscustomobject]@{ Type = 1; Start = 3; ErrorControl = 1; ImagePath = $serviceImage }
        }
        throw 'Unexpected synthetic registry observation.'
    }
    function Get-VbCablePackageEvidence([string]$PublishedInf) {
        & $script:realPackageEvidence $PublishedInf
    }
    & $script:realOwnership $script:owner.device_id
}
# Capture the real filesystem Test-Path. Only registry observations are a stub.
function Test-Path {
    param([string]$LiteralPath, [string]$PathType)
    if ($LiteralPath.StartsWith('HKLM:', [StringComparison]::Ordinal)) {
        if (-not $script:deleted) { return $true }
        if ($LiteralPath -ceq 'HKLM:\SYSTEM\CurrentControlSet\Services\VBAudioVACMME') {
            return ($script:cleanupNow -lt $script:serviceResidueUntil)
        }
        if ($LiteralPath -ceq ('HKLM:\SYSTEM\CurrentControlSet\Control\Class\' + $script:owner.driver_key)) {
            return ($script:cleanupNow -lt $script:softwareResidueUntil)
        }
        return $false
    }
    if ($PathType) { Microsoft.PowerShell.Management\Test-Path -LiteralPath $LiteralPath -PathType $PathType }
    else { Microsoft.PowerShell.Management\Test-Path -LiteralPath $LiteralPath }
}

try {
    Invoke-Contract 'The pinned INF closure requires CAT, INF, x64 and ARM64 membership' {
        $plan = @(Get-VbCableVerificationPlan $script:sourceText)
        Assert-Equal 4 $plan.Count 'Complete verification count'
        Assert-Equal 'vbaudio_cable64_win10.cat' $plan[0].file 'Standalone catalog'
        Assert-True ($null -eq $plan[0].catalog) 'Standalone catalog route'
        Assert-Equal 'vbMmeCable64_win10.inf|vbaudio_cable64_win10.sys|vbaudio_cable64arm_win10.sys' (($plan | Select-Object -Skip 1 | ForEach-Object { $_.file }) -join '|') 'Exact declared closure'
        Assert-Equal 3 @($plan | Where-Object { $_.catalog -ceq 'vbaudio_cable64_win10.cat' }).Count 'All member checks bind the same catalog'
    }
    Invoke-Contract 'The real amd64 package observer admits exact installed bytes without an ARM64 image' {
        $directory = New-InstalledPackageScenario
        $observed = & $script:realPackageEvidence 'oem42.inf'
        Assert-Equal 3 $observed.files.Count 'Exact installed amd64 file count'
        Assert-Equal 'vbMmeCable64_win10.inf|vbaudio_cable64_win10.cat|vbaudio_cable64_win10.sys' (($observed.files | ForEach-Object { $_.name }) -join '|') 'Installed architecture closure'
        Assert-True (-not (Test-Path -LiteralPath (Join-Path $directory 'vbaudio_cable64arm_win10.sys') -PathType Leaf)) 'No synthetic installed ARM64 file'
        foreach ($entry in $observed.files) {
            $actual = Get-VbCableFile (Join-Path $directory $entry.name)
            Assert-Equal $actual.sha256 $entry.file.sha256 'Actual installed file readback'
            Assert-Equal $actual.path $entry.file.path 'Actual installed file path'
        }
        Assert-Equal 4 @(Get-VbCableVerificationPlan $script:sourceText).Count 'Full pre-install signing closure is retained'
        $serviceImage = Join-Path $directory 'vbaudio_cable64_win10.sys'
        $nativeImage = $serviceImage.Replace('\System32\', '\system32\')
        Assert-True ($nativeImage -cne $serviceImage) 'The real regression requires distinct case spellings'
        $sameFile = Get-VbCableFile $nativeImage
        Assert-Equal (Get-VbCableFile $serviceImage).sha256 $sameFile.sha256 'Both case spellings read the actual pinned fixture'
        $held = [IO.File]::Open($serviceImage, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::None)
        try {
            $other = $null; $sharedIdentity = $false
            try { $other = [IO.File]::Open($nativeImage, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read) }
            catch [IO.IOException] {
                $sharedIdentity = (($_.Exception.GetBaseException().HResult -band 0xffff) -eq 32)
            } finally { if ($null -ne $other) { $other.Dispose() } }
            Assert-True $sharedIdentity 'Both spellings must encounter the same real sharing-violation owner'
        } finally { $held.Dispose() }
        $owner = Invoke-InstalledImageOwnership $directory $nativeImage
        Assert-Equal $serviceImage $owner.service_image 'Keep the original admitted service spelling'
        Assert-Equal 'Running' $owner.driver_state 'The complete ownership observer reaches native health'
        Assert-Equal 3 $owner.package.files.Count 'All actual installed member hashes remain required'
    }
    Invoke-Contract 'The real installed observer rejects missing changed foreign and wrongly published package bytes' {
        foreach ($name in @('vbMmeCable64_win10.inf', 'vbaudio_cable64_win10.cat', 'vbaudio_cable64_win10.sys')) {
            foreach ($change in @('missing', 'changed')) {
                $directory = New-InstalledPackageScenario
                $path = Join-Path $directory $name
                if ($change -ceq 'missing') { [IO.File]::Delete($path) }
                else { [IO.File]::WriteAllBytes($path, [byte[]]@(0)) }
                Assert-Throws { & $script:realPackageEvidence 'oem42.inf' } ('Changed installed member admitted: ' + $name + '/' + $change)
            }
        }
        foreach ($change in @('provider', 'class', 'version', 'inbox', 'architecture', 'published')) {
            $directory = New-InstalledPackageScenario
            switch ($change) {
                'provider' { $script:driverPackage.ProviderName = 'Foreign provider' }
                'class' { $script:driverPackage.ClassName = 'Foreign class' }
                'version' { $script:driverPackage.Version = '0.0.0.0' }
                'inbox' { $script:driverPackage.Inbox = $true }
                'architecture' { $script:driverPackage.OriginalFileName = $script:driverPackage.OriginalFileName.Replace('_amd64_', '_arm64_') }
                'published' { [IO.File]::WriteAllBytes((Join-Path $env:SystemRoot 'INF\oem42.inf'), [byte[]]@(0)) }
            }
            Assert-Throws { & $script:realPackageEvidence 'oem42.inf' } ('Foreign installed observation admitted: ' + $change)
        }
        $directory = New-InstalledPackageScenario
        $wrongName = Join-Path $directory 'vbaudio_cable64arm_win10.sys'
        [IO.File]::WriteAllBytes($wrongName, $script:payloads['vbaudio_cable64_win10.sys'])
        Assert-Throws { Invoke-InstalledImageOwnership $directory $wrongName } 'A different real filename must fail the DIRID13 image guard'
        $foreignDirectory = Join-Path ([IO.Path]::GetDirectoryName($directory)) 'vbmmecable64_win10.inf_amd64_0000000000000000'
        $null = [IO.Directory]::CreateDirectory($foreignDirectory)
        $foreignImage = Join-Path $foreignDirectory 'vbaudio_cable64_win10.sys'
        [IO.File]::WriteAllBytes($foreignImage, $script:payloads['vbaudio_cable64_win10.sys'])
        Assert-Equal (Get-VbCableFile (Join-Path $directory 'vbaudio_cable64_win10.sys')).sha256 (Get-VbCableFile $foreignImage).sha256 'The foreign-directory refusal is not merely missing or different bytes'
        Assert-Throws { Invoke-InstalledImageOwnership $directory $foreignImage } 'A different real package directory must fail complete path equality'
    }
    Invoke-Contract 'Missing, duplicate, extra or malformed declared sources fail closed' {
        foreach ($text in @(
            $script:sourceText.Replace('vbaudio_cable64arm_win10.sys=222', ''),
            $script:sourceText.Replace('vbaudio_cable64arm_win10.sys=222', 'vbaudio_cable64_win10.sys=222'),
            $script:sourceText.Replace('[Manufacturer]', ('extra.sys=222' + [Environment]::NewLine + '[Manufacturer]')),
            $script:sourceText.Replace('vbaudio_cable64_win10.sys=222', '../outside.sys=222'))) {
            Assert-Throws { Get-VbCableVerificationPlan $text } 'Changed INF source closure was admitted'
        }
    }
    Invoke-Contract 'The real producer verifies every member before its one exact installation' {
        Reset-Scenario
        Initialize-OwnedVbCableEndpoint | Out-Null
        Assert-Equal 'PASS' $script:saved.status 'Producer contract completion'
        Assert-Equal 2 $script:inventoryCalls 'Fresh initial and immediately pre-install inventories'
        Assert-Equal 4 $script:kernelCalls 'Fresh kernel verification count'
        Assert-Equal 5 $script:commands.Count 'Only four verifier commands and one installation'
        Assert-Equal 'verify|verify|verify|verify|install' (($script:commands | ForEach-Object { $_.arguments[0] }) -join '|') 'Actual command ordering'
        Assert-Equal 'VBAudioVACWDM' $script:commands[4].arguments[2] 'Literal declared hardware ID'
        Assert-Equal 'vbMmeCable64_win10.inf' ([IO.Path]::GetFileName($script:commands[4].arguments[1])) 'Exact selected INF'
        foreach ($index in 0..3) {
            $command = $script:commands[$index]
            $observed = $script:saved.kernel_verifications[$index]
            Assert-Equal 'verify|/kp|/v' (($command.arguments | Select-Object -First 3) -join '|') 'Required ordinary kernel-policy flags'
            Assert-True (-not ($command.arguments -contains '/pa')) 'Authenticode policy cannot replace kernel policy'
            Assert-True (-not ($command.arguments -contains '/o')) 'No incompatible explicit target-OS option'
            Assert-True ($null -eq $observed.os_policy) 'No unpassed target-OS argument is claimed'
            if ($index -eq 0) {
                Assert-Equal 4 $command.arguments.Count 'Standalone catalog has no catalog-selection or OS-version flags'
                Assert-Equal 'vbaudio_cable64_win10.cat' ([IO.Path]::GetFileName($command.arguments[3])) 'The standalone catalog target'
            } else {
                Assert-Equal 6 $command.arguments.Count 'Complete documented catalog-member command'
                Assert-Equal '/c' $command.arguments[3] 'Explicit pinned catalog selection'
                Assert-Equal 'vbaudio_cable64_win10.cat' ([IO.Path]::GetFileName($command.arguments[4])) 'Pinned member catalog'
                Assert-Equal $observed.file ([IO.Path]::GetFileName($command.arguments[5])) 'Exact observed member target'
            }
        }
        $hostVersion = [Environment]::OSVersion.Version
        Assert-Equal ('2:' + $hostVersion.Major + '.' + $hostVersion.Minor + '.' + $hostVersion.Build) $script:saved.host_os_version 'Actual current Windows host observation'
        Assert-Equal 'CURRENT_HOST_KERNEL_POLICY' $script:saved.kernel_verification_scope 'Kernel policy remains mandatory'
        Assert-Equal 'NOT_QUALIFIED' $script:saved.explicit_os_target_qualification 'No explicit target-OS qualification'
        Assert-Equal 'NOT_RUN' $script:saved.trust_store_changes 'No trust changes'
        Assert-Equal 'NOT_RUN' $script:saved.default_audio_route_changes 'No default routing changes'
    }
    Invoke-Contract 'Any actual kernel nonzero exit prevents DevCon and preserves the failed result' {
        foreach ($failedIndex in 0..3) {
            Reset-Scenario
            $script:failKernelAt = $failedIndex
            Assert-Throws { Initialize-OwnedVbCableEndpoint } 'Failed kernel verification reached installation'
            Assert-True (-not $script:installed) 'No installation after rejection'
            Assert-Equal 0 $script:copyCalls 'No DevCon preparation after rejection'
            Assert-Equal 'FAIL' $script:saved.status 'Failure receipt'
            Assert-Equal ($failedIndex + 1) $script:saved.kernel_verifications.Count 'Completed verdicts retained'
            Assert-Equal 1 $script:saved.kernel_verifications[-1].result.exit_code 'Actual failing exit retained'
        }
    }
    Invoke-Contract 'Existing or newly appearing service ownership blocks installation' {
        foreach ($phase in 1..2) {
            Reset-Scenario
            $script:preexistingAt = $phase
            Assert-Throws { Initialize-OwnedVbCableEndpoint } 'Pre-existing service was changed'
            Assert-True (-not $script:installed) 'No existing installation changed'
            Assert-Equal 0 @($script:commands | Where-Object { $_.arguments[0] -ceq 'install' }).Count 'No install command'
        }
    }
    Invoke-Contract 'Cleanup compares every actual device, software-key and package identity' {
        Reset-Scenario
        $expected = Copy-TestObject $script:owner
        foreach ($key in @('device_id', 'service', 'class_guid', 'driver_key', 'driver_version', 'service_image_raw', 'service_image', 'service_type', 'service_start', 'service_error_control')) {
            $changed = Copy-TestObject $expected
            $changed.$key = 'different-owned-identity'
            Assert-Throws { Assert-VbCableOwnershipEqual $expected $changed } ('Changed ownership admitted: ' + $key)
        }
        $changed = Copy-TestObject $expected
        $changed.hardware_ids = @('different-hardware')
        Assert-Throws { Assert-VbCableOwnershipEqual $expected $changed } 'Changed hardware admitted'
        $changed = Copy-TestObject $expected
        $changed.package.published_inf = 'oem43.inf'
        Assert-Throws { Assert-VbCableOwnershipEqual $expected $changed } 'Changed published INF admitted'
        $changed = Copy-TestObject $expected
        $changed.package.files[0].file.sha256 = ('f' * 64)
        Assert-Throws { Assert-VbCableOwnershipEqual $expected $changed } 'Changed installed image admitted'
        $changed = Copy-TestObject $expected
        $changed.driver_state = 'Stopped'
        $changed.device_status.ConfigManagerErrorCode = 10
        Assert-VbCableOwnershipEqual $expected $changed
    }
    Invoke-Contract 'Normal cleanup removes only the captured device and its published INF' {
        Reset-Scenario
        Initialize-OwnedVbCableEndpoint | Out-Null
        $receipt = Copy-TestObject $script:saved
        $script:commands.Clear()
        Remove-OwnedVbCableEndpoint $receipt
        Assert-Equal 'PASS' $script:saved.cleanup 'Owned normal cleanup'
        Assert-Equal 2 $script:commands.Count 'Exact bounded removal commands'
        Assert-Equal '/remove-device|ROOT\MEDIA\0001' ($script:commands[0].arguments -join '|') 'Exact device removal'
        Assert-Equal '/delete-driver|oem42.inf' ($script:commands[1].arguments -join '|') 'No wildcard, force, uninstall or reboot'
        Assert-Equal 'OBSERVED_ABSENCE' $script:saved.cleanup_registry_settlement.status 'Actual key absence, not request success'
        & {
            # Only time and registry observations are supplied at the boundary.
            # The shipped whole cleanup and unchanged final absence guard run.
            function Get-VbCableCleanupClock { $script:cleanupNow }
            function Wait-VbCableCleanupInterval { $script:cleanupNow += 0.25 }
            foreach ($key in @('service', 'software')) {
                Reset-Scenario
                Initialize-OwnedVbCableEndpoint | Out-Null
                $receipt = Copy-TestObject $script:saved
                $script:commands.Clear()
                if ($key -ceq 'service') { $script:serviceResidueUntil = 3.0 }
                else { $script:softwareResidueUntil = 3.0 }
                Remove-OwnedVbCableEndpoint $receipt
                Assert-Equal 'PASS' $script:saved.cleanup ('Asynchronous ' + $key + ' removal settled')
                $settled = $script:saved.cleanup_registry_settlement
                Assert-Equal 'OBSERVED_ABSENCE' $settled.status 'Read-only settlement requires absence'
                Assert-True ($settled.elapsed_seconds -ge 3 -and $settled.elapsed_seconds -lt 15) 'Actual delayed observations retained'
                Assert-True ($settled.observations.Count -gt 1 -and $settled.observations.Count -le 64) 'Finite complete observation history'
                Assert-True (-not $settled.observations[-1].service_key_present -and -not $settled.observations[-1].software_key_present) 'Both keys absent before final guard'
                Assert-Equal 2 $script:commands.Count 'Waiting adds no mutation command'
            }
            foreach ($key in @('service', 'software')) {
                Reset-Scenario
                Initialize-OwnedVbCableEndpoint | Out-Null
                $receipt = Copy-TestObject $script:saved
                $script:commands.Clear()
                if ($key -ceq 'service') { $script:serviceResidueUntil = 100.0 }
                else { $script:softwareResidueUntil = 100.0 }
                Assert-Throws { Remove-OwnedVbCableEndpoint $receipt } ('Persistent ' + $key + ' residue was admitted')
                Assert-Equal 'FAIL' $script:saved.cleanup 'Deadline never becomes cleanup PASS'
                Assert-True ($script:saved.cleanup_error.Contains('The exact owned service, software key or package remains')) 'Original refusal remains actionable'
                $settled = $script:saved.cleanup_registry_settlement
                Assert-Equal 'RESIDUE_AT_DEADLINE' $settled.status 'Persistent native residue recorded'
                Assert-True ($settled.elapsed_seconds -ge 15 -and $settled.observations.Count -le 64) 'Fixed finite settlement budget'
                Assert-Equal 'NOT_RUN' $settled.additional_removal 'No extra service or registry deletion'
                Assert-Equal 2 $script:commands.Count 'Only original device/package deletion'
            }
        }
    }
    Invoke-Contract 'Changed native ownership or foreign package use causes zero removal commands' {
        foreach ($failure in @('image', 'foreign')) {
            Reset-Scenario
            Initialize-OwnedVbCableEndpoint | Out-Null
            $receipt = Copy-TestObject $script:saved
            $script:commands.Clear()
            if ($failure -ceq 'image') { $script:owner.service_image = 'C:\Windows\other.sys' }
            else { $script:foreignUse = $true }
            Assert-Throws { Remove-OwnedVbCableEndpoint $receipt } 'Unowned cleanup was admitted'
            Assert-Equal 0 $script:commands.Count 'No destructive command after ownership disagreement'
            Assert-Equal 'FAIL' $script:saved.cleanup 'Cleanup failure retained'
        }
    }
    Invoke-Contract 'Unknown partial-install ownership cannot be converted into cleanup PASS' {
        Reset-Scenario
        Initialize-OwnedVbCableEndpoint | Out-Null
        $receipt = Copy-TestObject $script:saved
        $receipt.ownership = $null
        $script:commands.Clear()
        Assert-Throws { Remove-OwnedVbCableEndpoint $receipt } 'Unproven partial ownership was removed'
        Assert-Equal 0 $script:commands.Count 'Unproven partial device retained'
        # Diagnostics retain the original refusal and cannot emit ownership or
        # authorize another deletion, even after their metadata read fails.
        $before = $script:commands.Count
        $diagnostic = New-VbCableCleanupMismatch ([pscustomobject]@{ exit_code = 0 }) $script:owner
        Assert-Equal 'The exact owned service, software key or package remains; no cleanup PASS is claimed.' $diagnostic.Message 'Original cleanup refusal retained'
        $row = $diagnostic.Data['VBCABLE_CLEANUP_OBSERVATION'] | ConvertFrom-Json
        Assert-Equal 'OBSERVED_AFTER_ORIGINAL_REFUSAL' $row.status 'Later observation is distinguished from original guard operands'
        Assert-Equal 1 $row.remaining_published_inf_count 'Exact remaining package count'
        Assert-True $row.service_key_present 'Actual boundary fixture service residue is recorded'
        Assert-True $row.software_key_present 'Actual boundary fixture software-key residue is recorded'
        Assert-Equal 'REFUSED' $row.cleanup_permission 'Diagnostic never permits cleanup'
        Assert-Equal $before $script:commands.Count 'No additional native removal command'
        Assert-Equal 'OBSERVED_AFTER_ORIGINAL_REFUSAL' $row.service_key_details.status 'Empty retained key is distinguished from absence'
        Assert-Equal 0 $row.service_key_details.value_count 'Actual empty key value count'
        Assert-Equal 0 @($row.service_key_details.values).Count 'Empty value inventory is an array'
        Assert-Equal 0 @($row.service_key_details.subkeys).Count 'Empty immediate subkey inventory'
        Assert-True $script:serviceResidueKey.Disposed 'Read-only diagnostic handle is closed'
        $script:serviceResidueKey = New-TestServiceResidueKey ([ordered]@{
            Start = @{ kind = 'DWord'; value = [int]3 }
            DeleteFlag = @{ kind = 'DWord'; value = [int]1 }
            ImagePath = @{ kind = 'ExpandString'; value = '%SystemRoot%\System32\drivers\owned.sys' }
            Owners = @{ kind = 'MultiString'; value = [string[]]@('oem42.inf', 'owned-fixture.inf') }
            UnknownBinary = @{ kind = 'Binary'; value = [byte[]]@(0, 1, 2) }
            ErrorControl = @{ kind = 'String'; value = 'unexpected type' }
        }) @('Enum', 'Parameters')
        $typed = New-VbCableCleanupMismatch ([pscustomobject]@{ exit_code = 0 }) $script:owner
        $details = ($typed.Data['VBCABLE_CLEANUP_OBSERVATION'] | ConvertFrom-Json).service_key_details
        Assert-Equal 'HKLM:\SYSTEM\CurrentControlSet\Services\VBAudioVACMME' $details.path 'Only the exact fixed service key'
        Assert-Equal 'READ_ONLY' $details.access 'Diagnostic cannot request write access'
        Assert-True (-not $details.recursive) 'Only immediate names, no child traversal'
        Assert-Equal 6 $details.value_count 'All actual typed value names retained'
        Assert-Equal 'Enum|Parameters' ($details.subkeys -join '|') 'Immediate subkeys are names only'
        Assert-Equal 'Start|DeleteFlag|ImagePath|Owners|UnknownBinary|ErrorControl' (($details.values | ForEach-Object { $_.name }) -join '|') 'Actual names retain their native spelling'
        Assert-Equal 'DWord|DWord|ExpandString|MultiString|Binary|String' (($details.values | ForEach-Object { $_.kind }) -join '|') 'Actual registry kinds are independent of expected kinds'
        Assert-Equal 1 $details.values[1].value 'Actual deletion marker is observed without changing it'
        Assert-Equal '%SystemRoot%\System32\drivers\owned.sys' $details.values[2].value 'Environment placeholder remains literal'
        Assert-Equal 'oem42.inf|owned-fixture.inf' ($details.values[3].value -join '|') 'Bounded multi-string retains actual members'
        Assert-Equal 'NOT_READ_NOT_ALLOWLISTED' $details.values[4].value_status 'Unknown binary contents are never read'
        Assert-Equal 'NOT_READ_UNEXPECTED_KIND' $details.values[5].value_status 'Unexpected known value kind is reported, not coerced'
        Assert-True (-not $script:serviceResidueKey.Calls.Contains('GetValue:UnknownBinary')) 'No read of non-allowlisted data'
        Assert-True (-not $script:serviceResidueKey.Calls.Contains('GetValue:ErrorControl')) 'No read after kind mismatch'
        Assert-True $script:serviceResidueKey.Disposed 'Typed handle is closed'
        Assert-Equal $diagnostic.Message $typed.Message 'Typed diagnostics retain the original refusal'
        $script:serviceResidueKey = New-TestServiceResidueKey
        $script:serviceResidueKey.ValueCount = 33; $script:serviceResidueKey.SubKeyCount = 17
        $over = New-VbCableCleanupMismatch ([pscustomobject]@{ exit_code = 0 }) $script:owner
        $details = ($over.Data['VBCABLE_CLEANUP_OBSERVATION'] | ConvertFrom-Json).service_key_details
        Assert-Equal 'NOT_READ_OVER_COUNT_BOUND' $details.value_inventory 'Overbound value inventory is not enumerated'
        Assert-Equal 'NOT_READ_OVER_COUNT_BOUND' $details.subkey_inventory 'Overbound subkey inventory is not enumerated'
        Assert-Equal 0 $script:serviceResidueKey.Calls.Count 'Count bounds precede native enumeration'
        Assert-True $script:serviceResidueKey.Disposed 'Overbound key still closes'
        $longName = 'n' * 257
        $script:serviceResidueKey = New-TestServiceResidueKey ([ordered]@{
            DisplayName = @{ kind = 'String'; value = ('v' * 1025) }
            $longName = @{ kind = 'DWord'; value = [int]1 }
        }) @(('s' * 257))
        $over = New-VbCableCleanupMismatch ([pscustomobject]@{ exit_code = 0 }) $script:owner
        $details = ($over.Data['VBCABLE_CLEANUP_OBSERVATION'] | ConvertFrom-Json).service_key_details
        Assert-Equal 'NOT_PRINTED_OVER_VALUE_BOUND_OR_TYPE_CHANGED' $details.values[0].value_status 'Overbound value text is withheld'
        Assert-Equal 'NOT_PRINTED_OVER_NAME_BOUND' $details.values[1].name_status 'Overbound value name is withheld'
        Assert-Equal 'NOT_PRINTED_OVER_NAME_BOUND' $details.subkeys[0].status 'Overbound immediate subkey is withheld'
        Assert-True (-not $script:serviceResidueKey.Calls.Contains('GetValueKind:' + $longName)) 'Overbound value name is not queried again'
        $script:serviceResidueReadError = 'secondary exact-key read failure'
        $failedRead = New-VbCableCleanupMismatch ([pscustomobject]@{ exit_code = 0 }) $script:owner
        $failedRow = $failedRead.Data['VBCABLE_CLEANUP_OBSERVATION'] | ConvertFrom-Json
        Assert-Equal 'READ_FAILED' $failedRow.service_key_details.status 'Key read failure is explicit'
        Assert-True ($failedRead.Data['VBCABLE_SERVICE_KEY_DIAGNOSTIC_ERROR'].Contains('secondary exact-key read failure')) 'Secondary key error is retained'
        Assert-Equal $diagnostic.Message $failedRead.Message 'Key read failure cannot mask the cleanup refusal'
        Assert-Equal 'REFUSED' $failedRow.cleanup_permission 'Read failure never earns cleanup permission'
        Assert-Equal $before $script:commands.Count 'Registry diagnostics add no native command'
        $script:serviceResidueReadError = $null
        & {
            function Get-WindowsDriver([switch]$Online) { throw [IO.IOException]::new('secondary diagnostic metadata failure') }
            $failed = New-VbCableCleanupMismatch ([pscustomobject]@{ exit_code = 0 }) $script:owner
            Assert-Equal $diagnostic.Message $failed.Message 'Diagnostic error cannot replace original refusal'
            Assert-True ($failed.Data['VBCABLE_DIAGNOSTIC_ERROR'].Contains('secondary diagnostic metadata failure')) 'Secondary diagnostic failure retained'
        }
    }
    Invoke-Contract 'A kernel rejection before any installation needs no device removal' {
        Reset-Scenario
        $script:failKernelAt = 0
        Assert-Throws { Initialize-OwnedVbCableEndpoint } 'Expected verifier rejection'
        $receipt = Copy-TestObject $script:saved
        $script:commands.Clear()
        Remove-OwnedVbCableEndpoint $receipt
        Assert-Equal 'PASS_NO_INSTALL' $script:saved.cleanup 'No-install cleanup has a distinct result'
        Assert-Equal 0 $script:commands.Count 'No cleanup command without installation'
    }
    Invoke-Contract 'Cleanup cannot borrow another run or pre-existing native device' {
        foreach ($change in @('run', 'attempt', 'preexisting')) {
            Reset-Scenario
            Initialize-OwnedVbCableEndpoint | Out-Null
            $receipt = Copy-TestObject $script:saved
            if ($change -ceq 'run') { $receipt.run_id = 'different' }
            elseif ($change -ceq 'attempt') { $receipt.run_attempt = '2' }
            else { $receipt.initial_device_ids = @('ROOT\MEDIA\0001') }
            $script:commands.Clear()
            Assert-Throws { Remove-OwnedVbCableEndpoint $receipt } 'Foreign receipt cleanup was admitted'
            Assert-Equal 0 $script:commands.Count 'No foreign cleanup command'
        }
    }
    Invoke-Contract 'The actual extractor retains all 31 ordinary members and rejects path aliases' {
        Reset-Scenario
        $archive = Join-Path $script:work 'fixture.zip'
        $zip = [IO.Compression.ZipFile]::Open($archive, [IO.Compression.ZipArchiveMode]::Create)
        try {
            foreach ($index in 0..30) {
                $entry = $zip.CreateEntry('retained-' + $index + '.txt')
                $stream = $entry.Open()
                try { $stream.WriteByte(65) } finally { $stream.Dispose() }
            }
        } finally { $zip.Dispose() }
        $rows = @(& $script:realExpand $archive (Join-Path $script:work 'full-package'))
        Assert-Equal 31 $rows.Count 'Complete ordinary inventory'
        Assert-True (@($rows | Where-Object { $_.bytes -ne 1 }).Count -eq 0) 'Actual expanded bytes retained'
        foreach ($badName in @('../outside.txt', 'CON.txt', 'duplicate.TXT')) {
            $badArchive = Join-Path $script:work ([Guid]::NewGuid().ToString('N') + '.zip')
            $zip = [IO.Compression.ZipFile]::Open($badArchive, [IO.Compression.ZipArchiveMode]::Create)
            try {
                $null = $zip.CreateEntry('duplicate.txt')
                $null = $zip.CreateEntry($badName)
            } finally { $zip.Dispose() }
            $destination = Join-Path $script:work ([Guid]::NewGuid().ToString('N'))
            Assert-Throws { & $script:realExpand $badArchive $destination } 'Unsafe archive path admitted'
        }
    }
    Invoke-Contract 'Primary failure survives multiple real owned-resource close failures and every owner is released' {
        $script:releaseTrace = [Collections.Generic.List[string]]::new()
        function New-DisposeFixture([string]$Name, [bool]$Fail) {
            $value = [pscustomobject]@{ Name = $Name; Fail = $Fail; Stream = [IO.MemoryStream]::new() }
            $value | Add-Member -MemberType ScriptMethod -Name Dispose -Value {
                $script:releaseTrace.Add($this.Name)
                $this.Stream.Dispose()
                if ($this.Fail) { throw ('close failure ' + $this.Name) }
            }
            $value
        }
        $one = New-DisposeFixture 'first' $true
        $two = New-DisposeFixture 'second' $true
        $three = New-DisposeFixture 'third' $false
        $original = $null
        try { throw 'original download or extraction failure' } catch { $original = $_ }
        $oldWarning = $WarningPreference
        try {
            $WarningPreference = 'SilentlyContinue'
            Close-VbCableResources @($one, $two, $three) $original
        } finally { $WarningPreference = $oldWarning }
        Assert-Equal 'original download or extraction failure' $original.Exception.Message 'Original failure retained'
        Assert-Equal 'first|second|third' ($script:releaseTrace -join '|') 'Every owner released in order'
        Assert-True (-not $one.Stream.CanRead -and -not $two.Stream.CanRead -and -not $three.Stream.CanRead) 'All actual owned streams closed'
        Assert-Equal 2 @($original.Exception.Data['VBCABLE_RESOURCE_CLEANUP_ERRORS']).Count 'Both secondary failures retained'
        $script:releaseTrace.Clear()
        $one = New-DisposeFixture 'first' $true
        $two = New-DisposeFixture 'second' $true
        $observed = $null
        try { Close-VbCableResources @($one, $two) } catch { $observed = $_ }
        Assert-True ($null -ne $observed) 'A close-only failure cannot publish success'
        Assert-True ($observed.Exception.ToString().Contains('close failure first')) 'First close-only failure retained'
        Assert-Equal 'first|second' ($script:releaseTrace -join '|') 'Later close still attempted'
    }
    Invoke-Contract 'The parent retains real file locks beyond a deadline until exact settlement and still returns failure' {
        Reset-Scenario
        $script:bridgeFixture = Join-Path $script:work 'bridge.py'
        $script:requestFixture = Join-Path $script:work 'vbcable-install.log.request.json'
        $script:responseFixture = Join-Path $script:work 'vbcable-install.log.process.json'
        [IO.File]::WriteAllText($script:bridgeFixture, 'unexecuted source identity fixture')
        [IO.File]::WriteAllText($script:requestFixture, '{"owned":"synthetic request"}')
        $lockedPath = Join-Path $script:work 'held-member.sys'
        [IO.File]::WriteAllText($lockedPath, 'unexecuted member')
        $script:heldMember = [IO.File]::Open($lockedPath, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
        $script:waitObservations = 0
        $child = [pscustomobject]@{}
        $child | Add-Member -MemberType ScriptMethod -Name WaitForExit -Value {
            param([int]$Milliseconds)
            Start-Sleep -Milliseconds 40
            $script:waitObservations += 1
            Assert-True $script:heldMember.CanRead 'Parent member lock must remain owned'
            if ($script:waitObservations -eq 2) {
                $marker = [IO.File]::ReadAllText((Join-Path $script:work 'vbcable-cleanup-pending.json')) | ConvertFrom-Json
                Assert-Equal 'PENDING' $marker.status 'Deadline records failure without dropping the owner'
            }
            if ($script:waitObservations -lt 4) { return $false }
            $report = [ordered]@{ schema = 1; kind = 'carr-owned-prerequisite-command'; status = 'COMPLETE'
                source_commit = $env:GITHUB_SHA; owned_family_cleanup = 'SETTLED'
                request_sha256 = (Get-VbCableFile $script:requestFixture).sha256
                script_sha256 = (Get-VbCableFile $script:bridgeFixture).sha256 }
            [IO.File]::WriteAllText($script:responseFixture, (ConvertTo-Json -InputObject $report))
            return $true
        }
        $oldWarning = $WarningPreference
        try {
            $WarningPreference = 'SilentlyContinue'
            $observed = Wait-VbCableSettlement $child $script:responseFixture $script:requestFixture $script:bridgeFixture .02
            Assert-True ($null -ne $observed.Failure) 'Late settlement must preserve the original deadline failure'
            Assert-True ($observed.Failure.Exception -is [TimeoutException]) 'Original deadline error retained'
            Assert-Equal 4 $script:waitObservations 'No early exit while native ownership remains pending'
            Assert-True $script:heldMember.CanRead 'Caller still owns its lock at the settlement boundary'
            $marker = [IO.File]::ReadAllText((Join-Path $script:work 'vbcable-cleanup-pending.json')) | ConvertFrom-Json
            Assert-Equal 'SETTLED' $marker.status 'Only the actual witness clears retained cleanup'
            $lateChild = [pscustomobject]@{}
            $lateChild | Add-Member -MemberType ScriptMethod -Name WaitForExit -Value {
                param([int]$Milliseconds)
                Start-Sleep -Milliseconds 40
                return $true
            }
            $late = Wait-VbCableSettlement $lateChild $script:responseFixture $script:requestFixture $script:bridgeFixture .02
            Assert-True ($null -ne $late.Failure -and $late.Failure.Exception -is [TimeoutException]) 'First poll crossing the deadline cannot become PASS'
            $savedWriter = (Get-Command Set-VbCableOwnerState).ScriptBlock
            $script:realStateWriter = $savedWriter
            Set-Item -Path Function:Set-VbCableOwnerState -Value {
                param([string]$RequestPath, [string]$Status, [string]$Reason)
                if ($Status -ceq 'SETTLED') { throw [IO.IOException]::new('injected settled-marker write failure') }
                & $script:realStateWriter $RequestPath $Status $Reason
            }
            try {
                Remove-Item -LiteralPath $script:responseFixture
                $script:waitObservations = 0
                $failedMarker = Wait-VbCableSettlement $child $script:responseFixture $script:requestFixture $script:bridgeFixture .02
                Assert-True ($failedMarker.Failure.Exception -is [TimeoutException]) 'Marker I/O must not replace the original deadline'
                Assert-True ($failedMarker.Failure.Exception.Data['VBCABLE_MARKER_UPDATE_ERROR'].Contains('injected settled-marker write failure')) 'Secondary marker failure is retained'
                $marker = [IO.File]::ReadAllText((Join-Path $script:work 'vbcable-cleanup-pending.json')) | ConvertFrom-Json
                Assert-Equal 'PENDING' $marker.status 'A failed marker rewrite cannot authorize later cleanup'
            } finally { Set-Item -Path Function:Set-VbCableOwnerState -Value $savedWriter }
        } finally { $WarningPreference = $oldWarning; $script:heldMember.Dispose() }
    }
    Invoke-Contract 'An exited bridge without its settlement witness cannot release the parent scope' {
        Reset-Scenario
        $script:bridgeFixture = Join-Path $script:work 'bridge.py'
        $script:requestFixture = Join-Path $script:work 'vbcable-install.log.request.json'
        $script:responseFixture = Join-Path $script:work 'vbcable-install.log.process.json'
        [IO.File]::WriteAllText($script:bridgeFixture, 'unexecuted source identity fixture')
        [IO.File]::WriteAllText($script:requestFixture, '{"owned":"synthetic request"}')
        $script:waitObservations = 0
        $child = [pscustomobject]@{}
        $child | Add-Member -MemberType ScriptMethod -Name WaitForExit -Value {
            param([int]$Milliseconds)
            $script:waitObservations += 1
            if ($script:waitObservations -eq 2) {
                $marker = [IO.File]::ReadAllText((Join-Path $script:work 'vbcable-cleanup-pending.json')) | ConvertFrom-Json
                Assert-Equal 'PENDING' $marker.status 'PID exit cannot clear pending native ownership'
                $report = [ordered]@{ schema = 1; kind = 'carr-owned-prerequisite-command'; status = 'FAIL'
                    source_commit = $env:GITHUB_SHA; owned_family_cleanup = 'SETTLED'
                    request_sha256 = (Get-VbCableFile $script:requestFixture).sha256
                    script_sha256 = (Get-VbCableFile $script:bridgeFixture).sha256 }
                [IO.File]::WriteAllText($script:responseFixture, (ConvertTo-Json -InputObject $report))
            }
            return $true
        }
        $oldWarning = $WarningPreference
        try {
            $WarningPreference = 'SilentlyContinue'
            $observed = Wait-VbCableSettlement $child $script:responseFixture $script:requestFixture $script:bridgeFixture 1
            Assert-Equal 2 $script:waitObservations 'Wait continues past leader exit without a witness'
            Assert-True ($null -ne $observed.Failure) 'Missing completion proof remains a failure'
            Assert-Equal 'FAIL' $observed.Settlement.Response.status 'Failed command settlement is not command success'
        } finally { $WarningPreference = $oldWarning }
    }
    Invoke-Contract 'Pending native ownership blocks every later driver cleanup action' {
        Reset-Scenario
        Initialize-OwnedVbCableEndpoint | Out-Null
        $receipt = Copy-TestObject $script:saved
        $script:commands.Clear()
        [IO.File]::WriteAllText((Join-Path $script:work 'vbcable-cleanup-pending.json'),
            (ConvertTo-Json -InputObject ([ordered]@{ schema = 1; status = 'PENDING'; source_commit = $env:GITHUB_SHA
                run_id = $env:GITHUB_RUN_ID; run_attempt = $env:GITHUB_RUN_ATTEMPT; work_directory = $script:work })))
        Assert-Throws { Remove-OwnedVbCableEndpoint $receipt } 'Pending native ownership reached cleanup'
        Assert-Equal 0 $script:commands.Count 'No removal while native family settlement is unconfirmed'
    }
    Assert-Equal 18 $script:passed 'Exact source contract count'
    Write-Output 'PASS: 18 source-only VBCABLE producer contracts; driver trust/install/audio/NVDA NOT_RUN.'
} finally {
    foreach ($key in $oldEnvironment.Keys) { [Environment]::SetEnvironmentVariable($key, $oldEnvironment[$key]) }
    Microsoft.PowerShell.Management\Remove-Item -LiteralPath $script:temporary -Recurse -Force
}
