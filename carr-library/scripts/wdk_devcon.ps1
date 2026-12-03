# Installed WDK DevCon qualification only. Dot-sourcing never executes a tool,
# installs a driver, changes trust stores or downloads a prerequisite.
function Get-WdkDevConCandidates {
    if ([string]::IsNullOrWhiteSpace(${env:ProgramFiles(x86)})) {
        throw 'ProgramFiles(x86) is unavailable; an installed x64 WDK DevCon is required.'
    }
    $tools = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\Tools'
    @(
        (Join-Path $tools '10.0.26100.0\x64\devcon.exe'),
        (Join-Path $tools 'x64\devcon.exe')
    )
}

function Get-DevConSignerOrganization([Security.Cryptography.X509Certificates.X500DistinguishedName]$Name) {
    # Parse the actual O attribute, not a substring inside an unrelated CN.
    $organizations = @()
    foreach ($rdn in $Name.EnumerateRelativeDistinguishedNames($true)) {
        if ($rdn.HasMultipleElements) { throw 'Ambiguous DevCon signer distinguished name.' }
        if ($rdn.GetSingleElementType().Value -ceq '2.5.4.10') {
            $organizations += $rdn.GetSingleElementValue()
        }
    }
    if ($organizations.Count -ne 1 -or $organizations[0] -cne 'Microsoft Corporation') {
        throw 'DevCon must have an ordinary valid Microsoft Corporation signature.'
    }
    return $organizations[0]
}

function Open-QualifiedDevCon([string]$Path) {
    $full = [IO.Path]::GetFullPath($Path)
    $item = Get-Item -LiteralPath $full
    if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'DevCon must be a regular installed executable, not a reparse point.'
    }
    # A read-only sharing lock prevents replacement or writes while the native
    # signature, executable identity and copied/used bytes are checked.
    $stream = [IO.File]::Open($full, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try {
        if ($stream.Length -lt 64 -or $stream.Length -gt 16MB) {
            throw 'DevCon has an invalid executable size.'
        }
        $reader = [IO.BinaryReader]::new($stream, [Text.Encoding]::UTF8, $true)
        try {
            if ($reader.ReadUInt16() -ne 0x5a4d) { throw 'DevCon is not a PE executable.' }
            $stream.Position = 0x3c
            $pe = $reader.ReadInt32()
            if ($pe -lt 64 -or $pe -gt $stream.Length - 6) { throw 'DevCon has an invalid PE header.' }
            $stream.Position = $pe
            if ($reader.ReadUInt32() -ne 0x4550 -or $reader.ReadUInt16() -ne 0x8664) {
                throw 'DevCon must be an x64 PE executable.'
            }
        } finally { $reader.Dispose() }
        $signature = Get-AuthenticodeSignature -LiteralPath $full
        if ($signature.Status -ne [System.Management.Automation.SignatureStatus]::Valid -or
            $null -eq $signature.SignerCertificate) {
            throw "Ordinary Windows signature validation rejected DevCon: $($signature.Status)"
        }
        $certificate = $signature.SignerCertificate
        $organization = Get-DevConSignerOrganization $certificate.SubjectName
        $version = [Diagnostics.FileVersionInfo]::GetVersionInfo($full)
        if ($version.OriginalFilename -ine 'devcon.exe' -or
            [string]::IsNullOrWhiteSpace($version.FileVersion) -or
            [string]::IsNullOrWhiteSpace($version.ProductVersion)) {
            throw 'The signed x64 executable does not identify itself as versioned DevCon.'
        }
        $stream.Position = 0
        $hasher = [Security.Cryptography.SHA256]::Create()
        try { $digest = [Convert]::ToHexString($hasher.ComputeHash($stream)).ToLowerInvariant() }
        finally { $hasher.Dispose() }
        $stream.Position = 0
        $observation = [ordered]@{
            path = $full
            bytes = $stream.Length
            sha256 = $digest
            machine = 'x64'
            original_filename = $version.OriginalFilename
            file_version = $version.FileVersion
            product_version = $version.ProductVersion
            signature = [ordered]@{
                status = [string]$signature.Status
                signature_type = [string]$signature.SignatureType
                organization = $organization
                subject = $certificate.Subject
                issuer = $certificate.Issuer
                thumbprint = $certificate.Thumbprint
            }
        }
        return [pscustomobject]@{ Stream = $stream; Observation = $observation }
    } catch {
        $stream.Dispose()
        throw
    }
}

function Assert-DevConCopyIdentity($Expected, $Observed) {
    foreach ($key in @('bytes', 'sha256', 'machine', 'original_filename', 'file_version', 'product_version')) {
        if ($Expected[$key] -cne $Observed[$key]) { throw "DevCon changed before use: $key" }
    }
    foreach ($key in @('status', 'signature_type', 'organization', 'subject', 'issuer', 'thumbprint')) {
        if ($Expected.signature[$key] -cne $Observed.signature[$key]) {
            throw "DevCon signature identity changed before use: $key"
        }
    }
}

function Copy-InstalledWdkDevCon([string]$Destination) {
    if (Test-Path -LiteralPath $Destination) { throw 'The owned DevCon destination must be absent.' }
    $selected = $null
    $rejected = @()
    foreach ($candidate in @(Get-WdkDevConCandidates)) {
        try {
            $selected = Open-QualifiedDevCon $candidate
            break
        } catch {
            $rejected += "$candidate : $($_.Exception.Message)"
        }
    }
    if ($null -eq $selected) {
        throw ('No qualified installed Microsoft-signed x64 WDK DevCon was found. ' + ($rejected -join '; '))
    }
    try {
        $output = [IO.File]::Open($Destination, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
        try { $selected.Stream.CopyTo($output); $output.Flush($true) }
        finally { $output.Dispose() }
        $copied = Open-QualifiedDevCon $Destination
        try {
            Assert-DevConCopyIdentity $selected.Observation $copied.Observation
            return [ordered]@{
                schema = 1
                selection = 'installed_wdk_x64'
                source = $selected.Observation
                copied = $copied.Observation
                used = $null
            }
        } finally { $copied.Stream.Dispose() }
    } finally { $selected.Stream.Dispose() }
}
