param(
    [string]$SkillsRoot,
    [string]$Adapter,
    [switch]$WorkBuddy,
    [switch]$Upgrade,
    [switch]$UpgradeRules
)
$ErrorActionPreference='Stop'
$shared=Join-Path $env:USERPROFILE '.assethub\skills\assethub'
if (!$SkillsRoot) {
    if ($WorkBuddy) { $base=Join-Path $env:USERPROFILE '.workbuddy' }
    elseif ($env:CODEX_HOME) { $base=$env:CODEX_HOME }
    else { $base=Join-Path $env:USERPROFILE '.codex' }
    $SkillsRoot=Join-Path $base 'skills'
}
$folder=Join-Path $SkillsRoot 'assethub'
$dest=Join-Path $folder 'SKILL.md'
if ($Adapter) {
    $header=[IO.File]::ReadAllText((Resolve-Path -LiteralPath $Adapter).ProviderPath)
    if ($header -notmatch '(?m)^name: *assethub *\r?$' -or $header -notmatch '(?m)^description: *\S') {
        throw 'Provide an AssetHub adapter header with name and description.'
    }
    $body=$header.TrimEnd()+"`n`n"+[IO.File]::ReadAllText((Join-Path $PSScriptRoot 'loader.md'))
} else {
    if ($WorkBuddy) { $src='workbuddy\assethub\SKILL.md' } else { $src='assethub\SKILL.md' }
    $body=[IO.File]::ReadAllText((Join-Path $PSScriptRoot $src))
}
$common=Join-Path $shared 'COMMON.md'
$modules=Join-Path $shared 'references'
[IO.Directory]::CreateDirectory($modules) | Out-Null
if ($UpgradeRules) {
    # Explicit opt-in only. Retain a backup of each customized rule before replacement.
    foreach ($file in @('COMMON.md') + @(Get-ChildItem (Join-Path $PSScriptRoot 'references') -Filter '*.md' | ForEach-Object { 'references/'+$_.Name })) {
        $target=Join-Path $shared $file
        $source=Join-Path $PSScriptRoot $file
        if ((Test-Path -LiteralPath $target) -and (Get-FileHash -LiteralPath $target).Hash -ne (Get-FileHash -LiteralPath $source).Hash) {
            [IO.File]::Copy($target,($target+'.'+[guid]::NewGuid().ToString('N')+'.bak'))
            [IO.File]::Copy($source,$target,$true)
        }
    }
}
foreach ($name in 'search','outfit','similar','same-style','delivery','video','diagnostics'){
    $target=Join-Path $modules "$name.md"
    if (!(Test-Path -LiteralPath $target -PathType Leaf)){
        [IO.File]::Copy((Join-Path $PSScriptRoot "references\$name.md"),$target,$false)
    }
}
# Only migrate the known unmodified 1.7 stock rules; never replace a customized file.
if ((Test-Path -LiteralPath $common -PathType Leaf) -and
    (Get-FileHash -LiteralPath $common).Hash -eq '8c1b00c030821fb92fa5c8810df63f98f4da675477ecc2cb10be3ca8892cc756' -and
    [IO.Path]::GetFullPath($common) -ne [IO.Path]::GetFullPath((Join-Path $PSScriptRoot 'COMMON.md'))) {
    [IO.File]::Copy($common,($common+'.'+[guid]::NewGuid().ToString('N')+'.bak'))
    [IO.File]::Copy((Join-Path $PSScriptRoot 'COMMON.md'),$common,$true)
}
if (!(Test-Path -LiteralPath $common -PathType Leaf)) {
    [IO.Directory]::CreateDirectory($shared) | Out-Null
    [IO.File]::Copy((Join-Path $PSScriptRoot 'COMMON.md'),$common,$false)
}
if (![IO.File]::ReadAllText($common).Trim()) { throw "Empty rules: $common" }
[IO.Directory]::CreateDirectory($folder) | Out-Null
if (Test-Path -LiteralPath $dest) {
    if ([IO.File]::ReadAllText($dest) -ceq $body) { Write-Output "Current: $dest"; return }
    if (!$Upgrade) { throw "Different skill at $dest. Review it before using -Upgrade." }
    [IO.File]::Copy($dest,($dest+'.'+[guid]::NewGuid().ToString('N')+'.bak'))
}
[IO.File]::WriteAllText($dest,$body,[Text.UTF8Encoding]::new($false))
Write-Output "Installed: $dest"
