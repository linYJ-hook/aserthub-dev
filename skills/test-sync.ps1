$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$oldUser=$env:USERPROFILE; $oldCodex=$env:CODEX_HOME; try {
$env:USERPROFILE=Join-Path ([IO.Path]::GetTempPath()) ('test-'+[guid]::NewGuid().ToString('N'))
$env:CODEX_HOME=Join-Path $env:USERPROFILE '.codex'
$third=Join-Path $env:USERPROFILE '.third\skills'
& "$root/install-skill.ps1"
& "$root/install-skill.ps1" -WorkBuddy
& "$root/Add-Agent.ps1" -SkillsRoot $third
$shared=Join-Path $env:USERPROFILE '.assethub\skills\assethub\COMMON.md'
foreach($name in 'search','outfit','similar','same-style','delivery','video','diagnostics'){
    $target=Join-Path (Split-Path $shared) "references/$name.md"
    if((Get-FileHash $target).Hash -ne (Get-FileHash "$root/references/$name.md").Hash){throw $name}
}
foreach ($version in 'first','second') {
    [IO.File]::WriteAllText($shared,$version)
    & "$root/install-skill.ps1" -WorkBuddy
    foreach ($agent in '.codex','.workbuddy','.third') {
        $entry=Join-Path $env:USERPROFILE "$agent\skills\assethub\SKILL.md"
        $s=[IO.File]::ReadAllText($entry)
        $expectedLoader=[IO.File]::ReadAllText("$root/loader.md").Replace("`r`n","`n")
        if (!$s.Replace("`r`n","`n").EndsWith($expectedLoader,[StringComparison]::Ordinal)) {
            throw "Loader mismatch: $agent"
        }
        $actual=Get-Content -LiteralPath (Join-Path $env:USERPROFILE '.assethub\skills\assethub\COMMON.md') -Raw -Encoding UTF8 -ErrorAction Stop
        if($actual -cne $version){throw "Failed: $agent"}
    }
}
'PASS: three adapters / two revisions / reinstall preserved changes'

} finally { $env:USERPROFILE=$oldUser; $env:CODEX_HOME=$oldCodex }
