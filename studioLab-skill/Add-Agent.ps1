param(
    [Parameter(Mandatory=$true)][string]$SkillsRoot,
    [string]$Adapter=(Join-Path $PSScriptRoot 'adapter.example.md'),
    [switch]$Upgrade
)
$ErrorActionPreference='Stop'
if (!(Test-Path -LiteralPath (Join-Path $env:USERPROFILE '.assethub\skills\assethub\COMMON.md') -PathType Leaf)) {
    throw 'Install the common AssetHub rules first.'
}
& (Join-Path $PSScriptRoot 'install-skill.ps1') -SkillsRoot $SkillsRoot -Adapter $Adapter -Upgrade:$Upgrade
