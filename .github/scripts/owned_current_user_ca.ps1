param(
  [Parameter(Mandatory=$true)][ValidateSet('inventory','add','remove')][string]$Mode,
  [Parameter(Mandatory=$true)][string]$Certificate,
  [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{64}$')][string]$DerSha256,
  [Parameter(Mandatory=$true)][ValidatePattern('^[0-9A-F]{40}$')][string]$Thumbprint,
  [Parameter(Mandatory=$true)][string]$Result,
  [string]$Baseline,
  [string]$BaselineSha256
)
$ErrorActionPreference = 'Stop'
$expectedSubject = 'CN=Resonance synthetic local update qualification'
function Hash-Bytes([byte[]]$Bytes) {
  $algorithm=[Security.Cryptography.SHA256]::Create()
  try { return [Convert]::ToHexString($algorithm.ComputeHash($Bytes)).ToLowerInvariant() }
  finally { $algorithm.Dispose() }
}
function Read-Roots {
  $store=[Security.Cryptography.X509Certificates.X509Store]::new('Root','CurrentUser')
  try {
    $store.Open([Security.Cryptography.X509Certificates.OpenFlags]::ReadOnly)
    $rows=@($store.Certificates | ForEach-Object {
      @{thumbprint=$_.Thumbprint.ToUpperInvariant();sha256=(Hash-Bytes $_.RawData)}
    } | Sort-Object {$_.thumbprint},{$_.sha256})
    if ($rows.Count -gt 4096) { throw 'CurrentUser Root inventory exceeds the diagnostic bound.' }
    return $rows
  } finally { $store.Close(); $store.Dispose() }
}
function Root-Keys($Rows) {
  return @($Rows | ForEach-Object {$_.thumbprint+':'+$_.sha256} | Sort-Object)
}
function Require-Same($Left,$Right) {
  if ([string]::Join('|',@(Root-Keys $Left)) -cne [string]::Join('|',@(Root-Keys $Right))) {
    throw 'The exact retained CurrentUser Root inventory changed.'
  }
}
function Write-NewJson([string]$Path,$Value) {
  $bytes=[Text.UTF8Encoding]::new($false).GetBytes(($Value | ConvertTo-Json -Depth 12 -Compress))
  if ($bytes.Length -gt 1048576) { throw 'The owned certificate receipt exceeds its bound.' }
  $stream=[IO.File]::Open($Path,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::Read)
  try { $stream.Write($bytes,0,$bytes.Length); $stream.Flush($true) }
  finally { $stream.Dispose() }
}
$Certificate=[IO.Path]::GetFullPath($Certificate)
$Result=[IO.Path]::GetFullPath($Result)
$bytes=[IO.File]::ReadAllBytes($Certificate)
if ($bytes.Length -gt 16384 -or (Hash-Bytes $bytes) -cne $DerSha256) { throw 'Synthetic DER changed.' }
$certificateObject=[Security.Cryptography.X509Certificates.X509Certificate2]::new($bytes)
$record=@{schema='resonance-owned-current-user-ca-child/1';mode=$Mode;pid=$PID;
  scope='CurrentUser/Root';status='FAIL';thumbprint=$Thumbprint;der_sha256=$DerSha256;
  subject=$certificateObject.Subject;before=$null;after=$null;error=$null}
$store=$null
try {
  if ($certificateObject.Thumbprint.ToUpperInvariant() -cne $Thumbprint -or
      $certificateObject.Subject -cne $expectedSubject -or
      $certificateObject.Issuer -cne $expectedSubject -or $certificateObject.HasPrivateKey) {
    throw 'Use only the exact new public synthetic certificate.'
  }
  $record.before=@(Read-Roots)
  $certificateRows=@($record.before | Where-Object {$_.thumbprint -ceq $Thumbprint})
  if ($Mode -ne 'inventory') {
    if ($BaselineSha256 -cnotmatch '^[0-9a-f]{64}$') { throw 'A held baseline digest is required.' }
    $baselineBytes=[IO.File]::ReadAllBytes([IO.Path]::GetFullPath($Baseline))
    if ($baselineBytes.Length -gt 1048576 -or (Hash-Bytes $baselineBytes) -cne $BaselineSha256) {
      throw 'The independently retained baseline changed.'
    }
    $original=([Text.Encoding]::UTF8.GetString($baselineBytes) | ConvertFrom-Json)
    if ($original.schema -cne 'resonance-owned-current-user-ca-baseline/1' -or
        $original.der_sha256 -cne $DerSha256 -or $original.thumbprint -cne $Thumbprint -or
        @($original.roots | Where-Object {$_.thumbprint -ceq $Thumbprint}).Count -ne 0) {
      throw 'The certificate was not absent from the original inventory.'
    }
    if ($Mode -ceq 'add') {
      Require-Same $record.before $original.roots
      if ($certificateRows.Count -ne 0) { throw 'Never adopt an existing certificate.' }
    } elseif ($certificateRows.Count -gt 1 -or
        ($certificateRows.Count -eq 1 -and $certificateRows[0].sha256 -cne $DerSha256)) {
      throw 'Never remove a replaced or ambiguous certificate.'
    }
    # Durable admission evidence is written before the potentially modal native call.
    Write-NewJson ($Result+'.started.json') $record
    $store=[Security.Cryptography.X509Certificates.X509Store]::new('Root','CurrentUser')
    $store.Open([Security.Cryptography.X509Certificates.OpenFlags]::ReadWrite)
    if ($Mode -ceq 'add') {
      if (@($store.Certificates | Where-Object {$_.Thumbprint.ToUpperInvariant() -ceq $Thumbprint}).Count -ne 0) {
        throw 'The synthetic thumbprint appeared before the owned add.'
      }
      $store.Add($certificateObject)
    } elseif ($certificateRows.Count -eq 1) {
      $owned=@($store.Certificates | Where-Object {$_.Thumbprint.ToUpperInvariant() -ceq $Thumbprint})
      if ($owned.Count -ne 1 -or (Hash-Bytes $owned[0].RawData) -cne $DerSha256) {
        throw 'The owned certificate changed before removal.'
      }
      $store.Remove($owned[0])
    }
    $store.Close(); $store.Dispose(); $store=$null
  }
  $record.after=@(Read-Roots)
  if ($Mode -ceq 'inventory') { Require-Same $record.before $record.after }
  elseif ($Mode -ceq 'add') {
    Require-Same $record.after (@($original.roots)+@(@{thumbprint=$Thumbprint;sha256=$DerSha256}))
  } else { Require-Same $record.after $original.roots }
  $record.status='PASS'
} catch {
  $record.error=$_.Exception.ToString()
} finally {
  if ($null -ne $store) { $store.Close(); $store.Dispose() }
  $certificateObject.Dispose()
  Write-NewJson $Result $record
}
if ($record.status -cne 'PASS') { throw $record.error }
