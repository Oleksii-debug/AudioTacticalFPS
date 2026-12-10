
$ErrorActionPreference = 'Stop'
$res11ModuleHome = [IO.Path]::Combine($env:SystemRoot, 'System32\WindowsPowerShell\v1.0')
if (![IO.Path]::IsPathRooted($env:SystemRoot) -or $PSHOME -ine $res11ModuleHome -or
    $PSVersionTable.PSEdition -cne 'Desktop' -or $PSVersionTable.PSVersion.Major -ne 5 -or
    $PSVersionTable.PSVersion.Minor -ne 1 -or ![Environment]::Is64BitProcess) {
    throw 'The native helper requires the existing system Windows PowerShell 5.1 x64'
}
$res11StartupModulePath = $env:PSModulePath
$res11SystemModuleRoot = [IO.Path]::Combine($res11ModuleHome, 'Modules')
$env:PSModulePath = $res11SystemModuleRoot
$res11ModuleRecords = @()
foreach ($res11ModuleName in @('Microsoft.PowerShell.Utility','Microsoft.PowerShell.Management','CimCmdlets','NetSecurity')) {
    $res11ModuleBase = [IO.Path]::Combine($res11SystemModuleRoot, $res11ModuleName)
    $res11ModuleManifest = [IO.Path]::Combine($res11ModuleBase, $res11ModuleName + '.psd1')
    if (![IO.File]::Exists($res11ModuleManifest)) { throw 'A required absolute system module manifest is missing' }
    $res11Imported = @(Import-Module -Name $res11ModuleManifest -PassThru -ErrorAction Stop)
    if ($res11Imported.Count -ne 1 -or $res11Imported[0].Name -cne $res11ModuleName -or
        $res11Imported[0].ModuleBase -ine $res11ModuleBase) {
        throw 'A native helper module resolved outside its absolute system module directory'
    }
    $res11ModuleRecords += [pscustomobject]@{
        name=[string]$res11Imported[0].Name;version=[string]$res11Imported[0].Version;
        module_base=[string]$res11Imported[0].ModuleBase;manifest=$res11ModuleManifest
    }
}
$res11CommandOwners = [ordered]@{
    'Get-FileHash'='Microsoft.PowerShell.Utility';'ConvertTo-Json'='Microsoft.PowerShell.Utility';
    'ConvertFrom-Json'='Microsoft.PowerShell.Utility';'Compare-Object'='Microsoft.PowerShell.Utility';
    'Sort-Object'='Microsoft.PowerShell.Utility';'Select-Object'='Microsoft.PowerShell.Utility';
    'Get-Item'='Microsoft.PowerShell.Management';'Get-Content'='Microsoft.PowerShell.Management';
    'Test-Path'='Microsoft.PowerShell.Management';'Join-Path'='Microsoft.PowerShell.Management';
    'Get-CimInstance'='CimCmdlets';'Get-NetFirewallProfile'='NetSecurity';
    'Set-NetFirewallProfile'='NetSecurity';'Get-NetFirewallRule'='NetSecurity';
    'Get-NetFirewallApplicationFilter'='NetSecurity';'New-NetFirewallRule'='NetSecurity';
    'Remove-NetFirewallRule'='NetSecurity'
}
$res11CommandRecords = @()
foreach ($res11Owner in $res11CommandOwners.GetEnumerator()) {
    $res11Command = @(Get-Command -Name $res11Owner.Key -CommandType Cmdlet,Function -ErrorAction Stop)
    $res11ExpectedBase = [IO.Path]::Combine($res11SystemModuleRoot, $res11Owner.Value)
    if ($res11Command.Count -ne 1 -or $res11Command[0].ModuleName -cne $res11Owner.Value -or
        $null -eq $res11Command[0].Module -or $res11Command[0].Module.ModuleBase -ine $res11ExpectedBase) {
        throw 'A required native helper command did not resolve to its exact system module'
    }
    $res11CommandRecords += [pscustomobject]@{
        name=[string]$res11Command[0].Name;command_type=[string]$res11Command[0].CommandType;
        module_name=[string]$res11Command[0].ModuleName;
        module_base=[string]$res11Command[0].Module.ModuleBase
    }
}
$res11NativeModuleContext = [ordered]@{
    schema='carr-native-legacy-powershell-modules/1';status='MODULES_RESOLVED';
    powershell_version=[string]$PSVersionTable.PSVersion;edition=[string]$PSVersionTable.PSEdition;
    powershell_home=[string]$PSHOME;module_root=$res11SystemModuleRoot;
    module_path_at_script_start=$res11StartupModulePath;effective_module_path=$env:PSModulePath;
    modules=$res11ModuleRecords;commands=$res11CommandRecords;
    firewall_operations=0;model_calls=0;proof_scope='READ_ONLY_COMMAND_RESOLUTION'
}

$ErrorActionPreference = 'Stop'
$stage = $env:CARR_PROOF_FIREWALL_STAGE
$phase = $env:CARR_PROOF_FIREWALL_PHASE
$directory = $env:CARR_PROOF_FIREWALL_DIRECTORY
$program = $env:CARR_PROOF_FIREWALL_PROGRAM
$name = $env:CARR_PROOF_FIREWALL_NAME
if ($stage -notin @('install','after','cleanup') -or $phase -notin @('worker','supervisor') -or
    $name -cnotmatch '^RES11-qwen3-native-[0-9a-f]{32}$' -or
    ![IO.Path]::IsPathRooted($program) -or [IO.Path]::GetFileName($program) -cne 'llama-server.exe') {
    throw 'Invalid fixed native firewall operation'
}
function Write-First([string]$filename, $value) {
    $raw = ([Text.UTF8Encoding]::new($false)).GetBytes(($value | ConvertTo-Json -Depth 8) + [Environment]::NewLine)
    $stream = [IO.File]::Open((Join-Path $directory $filename), [IO.FileMode]::CreateNew,
                             [IO.FileAccess]::Write, [IO.FileShare]::None)
    try { $stream.Write($raw,0,$raw.Length); $stream.Flush($true) } finally { $stream.Dispose() }
}
function Profiles {
    $rows = @(Get-NetFirewallProfile | ForEach-Object {
        [pscustomobject]@{Name=[string]$_.Name;Enabled=[string]$_.Enabled}
    })
    if ($rows.Count -ne 3 -or @($rows.Name | Sort-Object -Unique).Count -ne 3 -or
        @($rows | Where-Object {$_.Name -notin @('Domain','Private','Public') -or $_.Enabled -notin @('True','False')}).Count -ne 0) {
        throw 'Unexpected firewall profile inventory'
    }
    return $rows
}
function Active-Rule {
    $active = @(Get-NetFirewallRule -PolicyStore ActiveStore -Name $name -ErrorAction Stop)
    $filters = @($active | Get-NetFirewallApplicationFilter | Select-Object -ExpandProperty Program)
    if ($active.Count -ne 1 -or $filters.Count -ne 1 -or $filters[0] -ine $program -or
        @($active | Where-Object {$_.Enabled -ne 'True' -or $_.Direction -ne 'Outbound' -or $_.Action -ne 'Block' -or $_.Profile -ne 'Any'}).Count -ne 0 -or
        @(Get-NetFirewallProfile -PolicyStore ActiveStore | Where-Object {$_.Enabled -ne 'True'}).Count -ne 0) {
        throw 'The exact native outbound block is not active'
    }
    return @{status='PASS';programs=@($program);rules=@($name);scope='one authenticated owned llama-server executable';attempt_measurement='NOT_MEASURED'}
}
if ($stage -eq 'install') {
    if (@(Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue).Count -ne 0) {
        throw 'A pre-existing firewall name must not be adopted'
    }
    $file = Get-Item -LiteralPath $program -ErrorAction Stop
    if ($file.Length -ne 5690880 -or (Get-FileHash -LiteralPath $program -Algorithm SHA256).Hash.ToLowerInvariant() -cne
        '9691cccc62823a54330bae6564d3ad6a8df20d8cfe0361f49f8a56921ae77699') {
        throw 'The isolated native executable is not the approved b6000 server'
    }
    $profiles = @(Profiles)
    Write-First 'firewall-profiles-before.json' $profiles
    Write-First 'firewall-owned.json' @{
        schema='carr-native-research-firewall-owner/1';name=$name;program=$program;
        server_sha256='9691cccc62823a54330bae6564d3ad6a8df20d8cfe0361f49f8a56921ae77699';
        source_lock_sha256='1211721f33f9621485fb8c2de164ff0d96484889e926138c42b90354abac9c10'
    }
    Set-NetFirewallProfile -Profile Domain,Private,Public -Enabled True
    New-NetFirewallRule -Name $name -DisplayName $name -Direction Outbound -Action Block -Profile Any -Program $program -Enabled True | Out-Null
    Write-First 'firewall-before.json' (Active-Rule)
} elseif ($stage -eq 'after') {
    Write-First 'firewall-after.json' (Active-Rule)
} else {
    $liveness = [ordered]@{status='UNKNOWN';processes=@();error=$null}
    try {
        $processes = @(Get-CimInstance -ClassName Win32_Process -Filter "Name='llama-server.exe'" -ErrorAction Stop)
        if (@($processes | Where-Object {[string]::IsNullOrWhiteSpace($_.ExecutablePath)}).Count -ne 0) {
            throw 'Cannot resolve a potentially live native server path'
        }
        $matching = @($processes | Where-Object {$_.ExecutablePath -ieq $program})
        $liveness.processes = @($matching | Select-Object ProcessId,ExecutablePath)
        if ($matching.Count -ne 0) { throw 'The owned native executable is still alive' }
        $liveness.status = 'QUIESCENT'
        Write-First ('firewall-cleanup-liveness-' + $phase + '.json') $liveness
        $profiles = @(Get-Content -LiteralPath (Join-Path $directory 'firewall-profiles-before.json') -Raw | ConvertFrom-Json)
        if ($profiles.Count -ne 3 -or @($profiles.Name | Sort-Object -Unique).Count -ne 3 -or
            @($profiles | Where-Object {$_.Name -notin @('Domain','Private','Public') -or $_.Enabled -notin @('True','False')}).Count -ne 0) {
            throw 'Cannot restore an unbound original firewall profile inventory'
        }
        $owned = @(Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue)
        if ($owned.Count -gt 0) {
            $filters = @($owned | Get-NetFirewallApplicationFilter | Select-Object -ExpandProperty Program)
            if ($owned.Count -ne 1 -or $filters.Count -ne 1 -or $filters[0] -ine $program -or
                @($owned | Where-Object {$_.Direction -ne 'Outbound' -or $_.Action -ne 'Block' -or $_.Profile -ne 'Any'}).Count -ne 0) {
                throw 'Refusing to remove unrelated firewall state'
            }
            $owned | Remove-NetFirewallRule
        }
        if (@(Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue).Count -ne 0) { throw 'Owned firewall rule remains' }
        foreach ($profile in $profiles) { Set-NetFirewallProfile -Name $profile.Name -Enabled $profile.Enabled }
        if (@(Compare-Object ($profiles | Sort-Object Name) (@(Profiles) | Sort-Object Name) -Property Name,Enabled).Count -ne 0) {
            throw 'Firewall profile restoration failed'
        }
        Write-First ('firewall-cleanup-' + $phase + '.json') @{status='PASS';name=$name;program=$program;owned_program_quiescent=$true}
    } catch {
        $message = $_.Exception.Message
        if (!(Test-Path -LiteralPath (Join-Path $directory ('firewall-cleanup-liveness-' + $phase + '.json')))) {
            $liveness.status = 'UNCONFIRMED'; $liveness.error = $message
            Write-First ('firewall-cleanup-liveness-' + $phase + '.json') $liveness
        }
        Write-First ('firewall-cleanup-' + $phase + '.json') @{
            status='NOT_RESTORED';name=$name;program=$program;error=$message;
            reason='Keep any remaining owned isolation until confirmed cleanup or runner teardown.'
        }
        throw
    }
}
