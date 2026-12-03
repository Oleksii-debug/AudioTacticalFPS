param(
    [Parameter(Mandatory=$true)][string]$ReportPath,
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{40}$')][string]$ProductRef,
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{40}$')][string]$DiagnosticRef
)

# One evaluation on a fresh GitHub-hosted Windows 2025 VM. This helper is not
# included in any product payload and is not a user-machine installation route.
# Terms reviewed for this evaluation: https://vb-audio.com/Services/licensing.htm
# The original package stays in RUNNER_TEMP until the disposable VM is discarded.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:EVALUATION_RUNNER_ENVIRONMENT -ne 'github-hosted' -or
    $env:RUNNER_OS -ne 'Windows' -or $env:RUNNER_ARCH -ne 'X64' -or
    $env:GITHUB_REPOSITORY -ne 'Oleksii-debug/AudioTacticalFPS' -or
    $env:GITHUB_EVENT_NAME -ne 'push' -or
    $env:GITHUB_REF -notlike 'refs/heads/resonance/nvda-endpoint-eval-*' -or
    $env:GITHUB_SHA -ne $DiagnosticRef -or -not $env:RUNNER_TEMP) {
    throw 'Endpoint evaluation is limited to its isolated GitHub-hosted diagnostic branch.'
}
$principal = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'The disposable evaluation runner must already be elevated.'
}
$os = Get-CimInstance Win32_OperatingSystem
if ($os.BuildNumber -ne '26100' -or -not [Environment]::Is64BitProcess) {
    throw 'This evaluation must run on the actual x64 Windows Server 2025 image.'
}
$temp = [IO.Path]::GetFullPath($env:RUNNER_TEMP)
$report = [IO.Path]::GetFullPath($ReportPath)
$reportRoot = [IO.Path]::GetFullPath((Join-Path $env:GITHUB_WORKSPACE 'product/carr-library/nvda-results'))
if (-not $report.StartsWith($reportRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase) -or
    -not (Test-Path -LiteralPath $reportRoot -PathType Container) -or
    (Test-Path -LiteralPath $report)) {
    throw 'Use a new bounded diagnostic receipt under the product observation directory.'
}
$expected = 'b950e39f01af1d04ea623c8f6d8eb9b6ea5c477c637295fabf20631c85116bfb'
$url = 'https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack45.zip'
$record = [ordered]@{
    schema = 1
    status = 'FAIL'
    scope = 'one-off disposable-runner endpoint prerequisite evaluation'
    product_commit = $ProductRef
    diagnostic_commit = $DiagnosticRef
    runner_environment = $env:EVALUATION_RUNNER_ENVIRONMENT
    os = $os.Caption
    os_build = $os.BuildNumber
    archive_url = $url
    archive_sha256 = $expected
    licensing_url = 'https://vb-audio.com/Services/licensing.htm'
    license_scope = 'install-and-test-first evaluation; no ongoing professional-use license assumed'
    product_distribution = 'NOT_INCLUDED'
    native_nvda = 'NOT_RUN'
    manual_listening = 'NOT_RUN'
    physical_audio = 'NOT_RUN'
}

function Pending-Restart {
    $found = @()
    foreach ($path in @(
        'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending',
        'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired'
    )) {
        if (Test-Path -LiteralPath $path) { $found += $path }
    }
    $pending = Get-ItemProperty -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager' -Name PendingFileRenameOperations -ErrorAction SilentlyContinue
    if ($null -ne $pending -and @($pending.PendingFileRenameOperations).Count -gt 0) {
        $found += 'Session Manager/PendingFileRenameOperations'
    }
    return $found
}

function Cable-Devices {
    return @(Get-CimInstance Win32_PnPEntity | Where-Object { @($_.HardwareID) -contains 'VBAudioVACWDM' })
}

# Read-only Core Audio identities plus real shared WASAPI initialization.
# No endpoint renaming/default-policy override, generated PCM, or replacement
# synthesizer is used. The separate unchanged NVDA probe must exercise eSpeak.
Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;

public static class ResonanceEvaluationEndpoint {
    [StructLayout(LayoutKind.Sequential)]
    struct PropertyKey {
        public Guid Format; public uint Id;
        public PropertyKey(string format, uint id) { Format = new Guid(format); Id = id; }
    }
    [StructLayout(LayoutKind.Explicit, Size = 24)]
    struct PropertyValue {
        [FieldOffset(0)] public ushort Type;
        [FieldOffset(8)] public IntPtr Text;
    }
    [DllImport("ole32.dll")] static extern int PropVariantClear(ref PropertyValue value);
    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")]
    class EnumeratorClass {}
    [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface Enumerator {
        [PreserveSig] int EnumAudioEndpoints(int flow, uint state, out IntPtr collection);
        [PreserveSig] int GetDefaultAudioEndpoint(int flow, int role, out Device device);
    }
    [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface Device {
        [PreserveSig] int Activate(ref Guid iid, uint context, IntPtr parameters,
                                  [MarshalAs(UnmanagedType.IUnknown)] out object value);
        [PreserveSig] int OpenPropertyStore(uint access, out Properties store);
        [PreserveSig] int GetId(out IntPtr id);
        [PreserveSig] int GetState(out uint state);
    }
    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface Properties {
        [PreserveSig] int GetCount(out uint count);
        [PreserveSig] int GetAt(uint index, out PropertyKey key);
        [PreserveSig] int GetValue(ref PropertyKey key, out PropertyValue value);
    }
    [ComImport, Guid("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface AudioClient {
        [PreserveSig] int Initialize(int shareMode, uint flags, long duration, long period,
                                    IntPtr format, ref Guid session);
        [PreserveSig] int GetBufferSize(out uint frames);
        [PreserveSig] int GetStreamLatency(out long latency);
        [PreserveSig] int GetCurrentPadding(out uint padding);
        [PreserveSig] int IsFormatSupported(int mode, IntPtr format, out IntPtr closest);
        [PreserveSig] int GetMixFormat(out IntPtr format);
    }
    public sealed class Endpoint {
        public string Role { get; set; }
        public string Id { get; set; }
        public string Name { get; set; }
        public string InterfaceName { get; set; }
        public uint State { get; set; }
        public uint BufferFrames { get; set; }
        public uint SampleRate { get; set; }
        public bool WasapiSharedInitialization { get; set; }
    }
    static string Read(Properties store, string format, uint id) {
        var key = new PropertyKey(format, id);
        PropertyValue value;
        int result = store.GetValue(ref key, out value);
        try {
            Marshal.ThrowExceptionForHR(result);
            if (value.Type != 31) throw new InvalidOperationException("Expected native endpoint string property.");
            return Marshal.PtrToStringUni(value.Text);
        } finally { PropVariantClear(ref value); }
    }
    public static Endpoint[] RequireDefaultRender() {
        var result = new List<Endpoint>();
        var enumerator = (Enumerator)new EnumeratorClass();
        try {
            for (int role = 0; role < 2; role++) {
                Device device = null; Properties properties = null; object activated = null;
                IntPtr identity = IntPtr.Zero, format = IntPtr.Zero;
                try {
                    Marshal.ThrowExceptionForHR(enumerator.GetDefaultAudioEndpoint(0, role, out device));
                    uint state;
                    Marshal.ThrowExceptionForHR(device.GetState(out state));
                    if (state != 1) throw new InvalidOperationException("Default render endpoint is not active.");
                    Marshal.ThrowExceptionForHR(device.GetId(out identity));
                    string id = Marshal.PtrToStringUni(identity);
                    if (String.IsNullOrEmpty(id)) throw new InvalidOperationException("Default render endpoint has no identity.");
                    Marshal.ThrowExceptionForHR(device.OpenPropertyStore(0, out properties));
                    string name = Read(properties, "a45c254e-df1c-4efd-8020-67d146a850e0", 14);
                    string hardware = Read(properties, "026e516e-b814-414b-83cd-856d6fef4822", 2);
                    if (hardware != "VB-Audio Virtual Cable")
                        throw new InvalidOperationException("Default render endpoint is not the freshly verified cable.");
                    Guid clientId = new Guid("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2");
                    Marshal.ThrowExceptionForHR(device.Activate(ref clientId, 23, IntPtr.Zero, out activated));
                    var client = (AudioClient)activated;
                    Marshal.ThrowExceptionForHR(client.GetMixFormat(out format));
                    if (format == IntPtr.Zero) throw new InvalidOperationException("WASAPI has no mix format.");
                    uint sampleRate = unchecked((uint)Marshal.ReadInt32(format, 4));
                    Guid session = Guid.Empty;
                    Marshal.ThrowExceptionForHR(client.Initialize(0, 0, 1000000, 0, format, ref session));
                    uint frames;
                    Marshal.ThrowExceptionForHR(client.GetBufferSize(out frames));
                    if (frames == 0 || sampleRate == 0) throw new InvalidOperationException("WASAPI returned an empty render buffer.");
                    result.Add(new Endpoint { Role = role == 0 ? "console" : "multimedia", Id = id,
                        Name = name, InterfaceName = hardware, State = state, BufferFrames = frames,
                        SampleRate = sampleRate, WasapiSharedInitialization = true });
                } finally {
                    if (format != IntPtr.Zero) Marshal.FreeCoTaskMem(format);
                    if (identity != IntPtr.Zero) Marshal.FreeCoTaskMem(identity);
                    if (activated != null) Marshal.ReleaseComObject(activated);
                    if (properties != null) Marshal.ReleaseComObject(properties);
                    if (device != null) Marshal.ReleaseComObject(device);
                }
            }
        } finally { Marshal.ReleaseComObject(enumerator); }
        return result.ToArray();
    }
}
'@

try {
    $pendingBefore = @(Pending-Restart)
    $record.pending_restart_before = $pendingBefore
    if ($pendingBefore.Count -ne 0) { throw 'The fresh evaluation image already requires a restart.' }
    $existing = @(Cable-Devices)
    $record.preexisting_cable_devices = $existing.Count
    if ($existing.Count -ne 0) { throw 'This evaluation requires a fresh VM without an existing VB-CABLE device.' }

    $stage = Join-Path $temp ('resonance-endpoint-evaluation-' + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $stage | Out-Null
    $archive = Join-Path $stage 'VBCABLE_Driver_Pack45.zip'
    $package = Join-Path $stage 'original-package'
    $client = [Net.Http.HttpClient]::new()
    $client.Timeout = [TimeSpan]::FromSeconds(60)
    $downloadCancellation = [Threading.CancellationTokenSource]::new([TimeSpan]::FromSeconds(60))
    $response = $null
    $inputStream = $null
    $outputStream = $null
    try {
        $response = $client.GetAsync($url, [Net.Http.HttpCompletionOption]::ResponseHeadersRead, $downloadCancellation.Token).GetAwaiter().GetResult()
        [void]$response.EnsureSuccessStatusCode()
        if ($response.RequestMessage.RequestUri.Scheme -ne 'https' -or
            $response.RequestMessage.RequestUri.Host -ne 'download.vb-audio.com') {
            throw 'The pinned vendor download redirected outside its HTTPS origin.'
        }
        if ($response.Content.Headers.ContentLength -gt 8MB) { throw 'Vendor archive exceeds the evaluation download limit.' }
        $inputStream = $response.Content.ReadAsStreamAsync().GetAwaiter().GetResult()
        $outputStream = [IO.File]::Open($archive, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
        $buffer = [byte[]]::new(65536)
        $total = 0
        $timer = [Diagnostics.Stopwatch]::StartNew()
        while (($read = $inputStream.ReadAsync($buffer, 0, $buffer.Length, $downloadCancellation.Token).GetAwaiter().GetResult()) -gt 0) {
            $total += $read
            if ($total -gt 8MB -or $timer.Elapsed.TotalSeconds -gt 60) { throw 'Vendor archive download exceeded its bounded allowance.' }
            $outputStream.Write($buffer, 0, $read)
        }
        $outputStream.Flush()
    } finally {
        if ($null -ne $outputStream) { $outputStream.Dispose() }
        if ($null -ne $inputStream) { $inputStream.Dispose() }
        if ($null -ne $response) { $response.Dispose() }
        $client.Dispose()
        $downloadCancellation.Dispose()
    }
    $actual = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actual -ne $expected) { throw 'Pinned VB-CABLE archive checksum mismatch.' }
    $record.archive_bytes = (Get-Item -LiteralPath $archive).Length
    $record.original_archive_preserved_in_runner_temp = $true

    # The whole exact archive is preserved; no signed driver or notice is edited.
    $zip = [IO.Compression.ZipFile]::OpenRead($archive)
    try {
        $destinationRoot = [IO.Path]::GetFullPath($package) + [IO.Path]::DirectorySeparatorChar
        $members = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
        foreach ($entry in $zip.Entries) {
            if ($entry.FullName.Contains('\') -or $entry.FullName.Contains(':')) { throw 'Unexpected vendor archive member path.' }
            $target = [IO.Path]::GetFullPath((Join-Path $package $entry.FullName))
            if (-not $target.StartsWith($destinationRoot, [StringComparison]::OrdinalIgnoreCase) -or
                -not $members.Add($target)) { throw 'Vendor archive member escapes or aliases its private extraction root.' }
        }
    } finally { $zip.Dispose() }
    [IO.Compression.ZipFile]::ExtractToDirectory($archive, $package)
    $catalogPath = Join-Path $package 'vbaudio_cable64_win10.cat'
    $setupPath = Join-Path $package 'VBCABLE_Setup_x64.exe'
    $catalog = Get-AuthenticodeSignature -LiteralPath $catalogPath
    $setupSignature = Get-AuthenticodeSignature -LiteralPath $setupPath
    if ($catalog.Status -ne 'Valid' -or $null -eq $catalog.SignerCertificate -or
        $catalog.SignerCertificate.Subject -notmatch '^CN=Microsoft Windows Hardware Compatibility Publisher,') {
        throw 'Microsoft driver catalog signature is not valid.'
    }
    if ($setupSignature.Status -ne 'Valid' -or $null -eq $setupSignature.SignerCertificate -or
        $setupSignature.SignerCertificate.Subject -notmatch 'BUREL VINCENT') {
        throw 'VB-Audio setup publisher signature is not valid.'
    }
    $record.catalog = [ordered]@{ status=$catalog.Status.ToString(); signer=$catalog.SignerCertificate.Subject; thumbprint=$catalog.SignerCertificate.Thumbprint; sha256=(Get-FileHash $catalogPath -Algorithm SHA256).Hash.ToLowerInvariant() }
    $record.setup = [ordered]@{ status=$setupSignature.Status.ToString(); signer=$setupSignature.SignerCertificate.Subject; thumbprint=$setupSignature.SignerCertificate.Thumbprint; sha256=(Get-FileHash $setupPath -Algorithm SHA256).Hash.ToLowerInvariant() }

    $setup = Start-Process -FilePath $setupPath -WorkingDirectory $package -ArgumentList @('-i', '-h') -WindowStyle Hidden -PassThru
    try {
        if (-not $setup.WaitForExit(120000)) {
            try { $setup.Kill($true); [void]$setup.WaitForExit(10000) } catch { }
            throw 'Vendor evaluation setup exceeded 120 seconds; the owned process tree was stopped where possible.'
        }
        $setup.Refresh()
        $record.setup_exit_code = $setup.ExitCode
        if ($setup.ExitCode -in @(3010, 1641)) { throw 'Vendor setup requires a reboot; this job cannot qualify an unrestarted endpoint.' }
        if ($setup.ExitCode -ne 0) { throw ('Vendor setup returned an unaccepted exit code: ' + $setup.ExitCode) }
    } finally { $setup.Dispose() }
    foreach ($service in @('AudioEndpointBuilder', 'Audiosrv')) {
        Start-Service -Name $service -ErrorAction Stop
    }
    $deadline = [DateTime]::UtcNow.AddSeconds(45)
    do {
        $devices = @(Cable-Devices)
        if ($devices.Count -gt 0 -and @($devices | Where-Object { $_.ConfigManagerErrorCode -ne 0 }).Count -eq 0) { break }
        Start-Sleep -Milliseconds 500
    } while ([DateTime]::UtcNow -lt $deadline)
    $record.pnp_devices = @($devices | Select-Object PNPDeviceID, Name, Status, ConfigManagerErrorCode)
    if ($devices.Count -eq 0 -or @($devices | Where-Object { $_.ConfigManagerErrorCode -ne 0 }).Count -ne 0) {
        throw 'The signed cable PnP device did not start without a reboot.'
    }
    $deviceIds = @($devices | Select-Object -ExpandProperty PNPDeviceID)
    $drivers = @(Get-CimInstance Win32_PnPSignedDriver | Where-Object { $deviceIds -contains $_.DeviceID })
    $record.installed_drivers = @($drivers | Select-Object DeviceID, DeviceName, DriverVersion, DriverProviderName, InfName, IsSigned, Signer)
    if ($drivers.Count -ne $devices.Count -or @($drivers | Where-Object { -not $_.IsSigned }).Count -ne 0) {
        throw 'The started PnP identities do not have matching signed-driver records.'
    }
    $pendingAfter = @(Pending-Restart)
    $record.pending_restart_after = $pendingAfter
    if ($pendingAfter.Count -ne 0) { throw 'The evaluation installation left a pending restart.' }

    $endpoints = $null
    $lastEndpointError = ''
    $deadline = [DateTime]::UtcNow.AddSeconds(30)
    do {
        try {
            $endpoints = @([ResonanceEvaluationEndpoint]::RequireDefaultRender())
            break
        } catch {
            $lastEndpointError = $_.Exception.Message
            Start-Sleep -Milliseconds 500
        }
    } while ([DateTime]::UtcNow -lt $deadline)
    if ($null -eq $endpoints -or $endpoints.Count -ne 2) {
        throw ('The real active/default WASAPI render endpoint is unavailable: ' + $lastEndpointError)
    }
    $record.default_render_endpoints = $endpoints
    $record.status = 'PASS'
    $record.cleanup = 'Original package and driver remain only in the disposable runner; no binary artifact is published.'
} catch {
    $record.failure = $_.Exception.Message
    throw
} finally {
    [IO.File]::WriteAllText($report, (($record | ConvertTo-Json -Depth 8) + [Environment]::NewLine), [Text.UTF8Encoding]::new($false))
    $record | ConvertTo-Json -Depth 8
}
