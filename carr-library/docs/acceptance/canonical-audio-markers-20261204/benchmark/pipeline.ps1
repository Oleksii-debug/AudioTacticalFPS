param([string]$Python, [string]$Producer, [string]$Destination, [int]$Cases, [string]$Mode)
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force $Destination | Out-Null
$OutputDirectory = Join-Path $Destination 'audio-ci-results'
New-Item -ItemType Directory -Force $OutputDirectory | Out-Null
Set-Location -LiteralPath $Destination
if ($Mode -eq 'legacy') {
    & $Python -u $Producer --cases $Cases --destination $OutputDirectory --mode stdout 2>&1 | ForEach-Object {
        $line = [string]$_
        if ($line.StartsWith('CASE_START ')) {
            $line.Substring(0, [Math]::Min(512, $line.Length)) | Set-Content -LiteralPath audio-ci-results/audio-source-last-start.txt -Encoding utf8
        } elseif ($line.StartsWith('CASE_END ')) {
            $line.Substring(0, [Math]::Min(512, $line.Length)) | Set-Content -LiteralPath audio-ci-results/audio-source-last-end.txt -Encoding utf8
        }
        $_
    }
} elseif ($Mode -eq 'python-markers') {
    & $Python -u $Producer --cases $Cases --destination $OutputDirectory --mode python-markers 2>&1
} else {
    & $Python -u $Producer --cases $Cases --destination $OutputDirectory --mode stdout 2>&1
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
