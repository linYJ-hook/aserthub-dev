param([Parameter(Mandatory)][ValidateSet('legacy','trial')][string]$Mode)
$ErrorActionPreference = 'Stop'
$flag = Join-Path $env:LOCALAPPDATA 'AssetHub\legacy-search.flag'
if ($Mode -eq 'legacy') {
    Set-Content -LiteralPath $flag -Value 'legacy' -Encoding ASCII
} elseif (Test-Path -LiteralPath $flag) {
    Remove-Item -LiteralPath $flag
}
Write-Output "AssetHub search mode = $Mode"
