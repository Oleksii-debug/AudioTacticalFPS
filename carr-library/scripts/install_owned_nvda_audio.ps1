param(
    [Parameter(Mandatory = $true)][string]$InfPath,
    [Parameter(Mandatory = $true)][string]$RegistrationPath
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if (-not $IsWindows -or -not [Environment]::Is64BitProcess -or
    $env:GITHUB_ACTIONS -cne 'true' -or $env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or
    $env:RUNNER_OS -cne 'Windows') {
    throw 'Owned audio installation requires a disposable 64-bit GitHub-hosted Windows runner.'
}
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]::new($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Ordinary driver installation requires the hosted runner administrator token.'
}
$runnerRoot = [IO.Path]::GetFullPath($env:RUNNER_TEMP).TrimEnd('\') + '\'
$inf = [IO.Path]::GetFullPath($InfPath)
$registration = [IO.Path]::GetFullPath($RegistrationPath)
if (-not $inf.StartsWith($runnerRoot, [StringComparison]::OrdinalIgnoreCase) -or
    -not $registration.StartsWith($runnerRoot, [StringComparison]::OrdinalIgnoreCase) -or
    [IO.Path]::GetDirectoryName($inf) -cne [IO.Path]::GetDirectoryName($registration) -or
    [IO.Path]::GetFileName($inf) -cne 'vbMmeCable64_win10.inf' -or
    [IO.Path]::GetFileName($registration) -cne 'registered-device.txt' -or
    (Test-Path -LiteralPath $registration)) {
    throw 'Use the pinned INF and absent registration receipt in the same owned temporary directory.'
}
if (@(Get-CimInstance Win32_Process -Filter "Name = 'nvda.exe' OR Name = 'nvda_noUIAccess.exe' OR Name = 'nvda_slave.exe'").Count -ne 0) {
    throw 'An NVDA instance already exists; no driver will be installed.'
}
$matching = @(Get-CimInstance Win32_PnPEntity -Filter "ClassGuid = '{4d36e96c-e325-11ce-bfc1-08002be10318}'" |
    Where-Object { @($_.HardwareID) -contains 'VBAudioVACWDM' })
if ($matching.Count -ne 0) { throw 'An existing VB-CABLE hardware instance must not be changed.' }
$pins = @(
    @('vbMmeCable64_win10.inf', 11361, 'cecf9181b6c85842d707330efc594824a749a1d9e01db46eba0e60e72f0a66ee'),
    @('vbaudio_cable64_win10.sys', 144632, '7ebcbbe7004d185f7b29613cd27fdc2dd71c1712224b767a74d2f66bdc33a7ef'),
    @('vbaudio_cable64_win10.cat', 12993, '5d24c17858b49ad83bb856c66c24c5c2aecdb89cbaae2f8179c15d351124fa9f'),
    @('vbaudio_cable64arm_win10.sys', 152824, '85c217af826c2e1d478b52afc7c2248889c8478030d44e8134bd4c23b8915216')
)
foreach ($pin in $pins) {
    $path = Join-Path ([IO.Path]::GetDirectoryName($inf)) $pin[0]
    if ((Get-Item -LiteralPath $path).Length -ne $pin[1] -or
        (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() -cne $pin[2]) {
        throw "The owned installer rejected altered pinned driver bytes: $($pin[0])"
    }
}
foreach ($leaf in @('vbaudio_cable64_win10.sys', 'vbaudio_cable64_win10.cat')) {
    $signature = Get-AuthenticodeSignature -LiteralPath (Join-Path ([IO.Path]::GetDirectoryName($inf)) $leaf)
    if ([string]$signature.Status -cne 'Valid') { throw "Normal Windows trust rejected $leaf : $($signature.Status)" }
}
# Standard Windows APIs only. No third-party devcon, trust-store import, force
# installation, test signing, Secure Boot change, or code-integrity alteration.
# https://learn.microsoft.com/windows/win32/api/setupapi/nf-setupapi-setupdicreatedeviceinfow
# https://learn.microsoft.com/windows/win32/api/newdev/nf-newdev-updatedriverforplugandplaydevicesw
Add-Type -TypeDefinition @'
using System;
using System.ComponentModel;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

[assembly: DefaultDllImportSearchPaths(DllImportSearchPath.System32)]

public static class ResonanceOwnedAudioDevice {
    [StructLayout(LayoutKind.Sequential)]
    private struct SP_DEVINFO_DATA {
        public UInt32 cbSize;
        public Guid ClassGuid;
        public UInt32 DevInst;
        public IntPtr Reserved;
    }
    [DllImport("setupapi.dll", CharSet=CharSet.Unicode, ExactSpelling=true, SetLastError=true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool SetupDiGetINFClassW(string inf, out Guid guid,
        StringBuilder name, UInt32 size, out UInt32 required);
    [DllImport("setupapi.dll", ExactSpelling=true, SetLastError=true)]
    private static extern IntPtr SetupDiCreateDeviceInfoList(ref Guid guid, IntPtr parent);
    [DllImport("setupapi.dll", CharSet=CharSet.Unicode, ExactSpelling=true, SetLastError=true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool SetupDiCreateDeviceInfoW(IntPtr set, string name,
        ref Guid guid, string description, IntPtr parent, UInt32 flags, ref SP_DEVINFO_DATA data);
    [DllImport("setupapi.dll", ExactSpelling=true, SetLastError=true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool SetupDiSetDeviceRegistryPropertyW(IntPtr set,
        ref SP_DEVINFO_DATA data, UInt32 property, byte[] value, UInt32 bytes);
    [DllImport("setupapi.dll", ExactSpelling=true, SetLastError=true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool SetupDiCallClassInstaller(UInt32 request, IntPtr set, ref SP_DEVINFO_DATA data);
    [DllImport("setupapi.dll", CharSet=CharSet.Unicode, ExactSpelling=true, SetLastError=true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool SetupDiGetDeviceInstanceIdW(IntPtr set,
        ref SP_DEVINFO_DATA data, StringBuilder id, UInt32 size, out UInt32 required);
    [DllImport("setupapi.dll", ExactSpelling=true, SetLastError=true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool SetupDiDestroyDeviceInfoList(IntPtr set);
    [DllImport("newdev.dll", CharSet=CharSet.Unicode, ExactSpelling=true, SetLastError=true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool UpdateDriverForPlugAndPlayDevicesW(IntPtr parent,
        string hardwareId, string inf, UInt32 flags, [MarshalAs(UnmanagedType.Bool)] out bool reboot);

    private static void Check(bool result, string operation) {
        if (!result) throw new Win32Exception(Marshal.GetLastWin32Error(), operation);
    }

    public static void Install(string inf, string registration) {
        Guid media = new Guid("4d36e96c-e325-11ce-bfc1-08002be10318");
        Guid actualClass;
        UInt32 required;
        StringBuilder className = new StringBuilder(256);
        Check(SetupDiGetINFClassW(inf, out actualClass, className, 256, out required), "Read INF class");
        if (actualClass != media) throw new InvalidOperationException("Pinned INF is not a media device.");
        IntPtr set = SetupDiCreateDeviceInfoList(ref media, IntPtr.Zero);
        if (set == new IntPtr(-1)) throw new Win32Exception(Marshal.GetLastWin32Error(), "Create owned device list");
        SP_DEVINFO_DATA data = new SP_DEVINFO_DATA();
        data.cbSize = (UInt32)Marshal.SizeOf(typeof(SP_DEVINFO_DATA));
        bool registered = false, installed = false;
        try {
            // DICD_GENERATE_ID creates a new ROOT\RESONANCE_NVDA_AUDIO instance.
            Check(SetupDiCreateDeviceInfoW(set, "RESONANCE_NVDA_AUDIO", ref media,
                "Resonance owned NVDA audio", IntPtr.Zero, 0x1, ref data), "Create owned root device");
            byte[] hardware = Encoding.Unicode.GetBytes("VBAudioVACWDM\0\0");
            Check(SetupDiSetDeviceRegistryPropertyW(set, ref data, 0x1,
                hardware, (UInt32)hardware.Length), "Set exact owned hardware ID");
            Check(SetupDiCallClassInstaller(0x19, set, ref data), "Register owned root device");
            registered = true;
            StringBuilder instance = new StringBuilder(4096);
            Check(SetupDiGetDeviceInstanceIdW(set, ref data, instance, 4096, out required),
                "Read registered owned instance");
            // Persist identity immediately after registration and before driver
            // installation. Parent cleanup can remove a partial node even when
            // no driver service was created, including after this child times out.
            using (FileStream stream = new FileStream(registration, FileMode.CreateNew,
                    FileAccess.Write, FileShare.Read)) {
                using (StreamWriter writer = new StreamWriter(stream, new UTF8Encoding(false), 1024, true)) {
                    writer.WriteLine(instance.ToString());
                    writer.WriteLine(media.ToString("D"));
                    writer.WriteLine("VBAudioVACWDM");
                    writer.Flush();
                }
                stream.Flush(true);
            }
            bool reboot;
            // INSTALLFLAG_NONINTERACTIVE fails if any user interaction is needed.
            // Fresh-host checks prove our new node is the sole matching instance.
            Check(UpdateDriverForPlugAndPlayDevicesW(IntPtr.Zero, "VBAudioVACWDM",
                inf, 0x4, out reboot), "Install normally signed owned driver");
            if (reboot) throw new InvalidOperationException("Owned audio installation requires a reboot.");
            installed = true;
            Console.WriteLine("Installed owned audio instance: " + instance.ToString());
        } finally {
            if (registered && !installed && !SetupDiCallClassInstaller(0x5, set, ref data)) {
                Console.Error.WriteLine("Exact owned-device rollback error: " + Marshal.GetLastWin32Error());
            }
            SetupDiDestroyDeviceInfoList(set);
        }
    }
}
'@
[ResonanceOwnedAudioDevice]::Install($inf, $registration)
exit 0
