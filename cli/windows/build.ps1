param([string]$SkillFile,[string]$WorkBuddyFile,[string]$CommonFile)
$ErrorActionPreference = 'Stop'
$sourceRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$skillsRoot = Join-Path $sourceRoot 'skills'
if (!$SkillFile) {
    $SkillFile = Join-Path $skillsRoot 'assethub\SKILL.md'
    if (!$WorkBuddyFile) { $WorkBuddyFile = Join-Path $skillsRoot 'workbuddy\assethub\SKILL.md' }
}
Push-Location $PSScriptRoot
try {
    if (!(Test-Path -LiteralPath $SkillFile -PathType Leaf)) { throw 'Pass -SkillFile with the absolute path of assethub/SKILL.md' }
    if (!$CommonFile) { $CommonFile=Join-Path (Split-Path (Split-Path $SkillFile)) 'COMMON.md' }
    if (!(Test-Path -LiteralPath $CommonFile -PathType Leaf)) { throw 'Pass -CommonFile with the shared AssetHub rules' }
    $csc="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
    & $csc /nologo /codepage:65001 /platform:x64 /optimize /r:System.Web.Extensions.dll /out:assethub.exe Cli.cs
    if($LASTEXITCODE){ throw 'CLI build failed' }
    $common=@('/nologo','/codepage:65001','/platform:x64','/optimize','/target:winexe','/win32manifest:app.manifest','/r:System.Drawing.dll','/r:System.Windows.Forms.dll',"/resource:$SkillFile,skill","/resource:$CommonFile,rules")
    foreach($name in 'search','outfit','similar','same-style','delivery','video','diagnostics'){
        $module=Join-Path (Split-Path $CommonFile) "references\$name.md"
        if(!(Test-Path -LiteralPath $module -PathType Leaf)){throw "Missing $module"}
        $common+="/resource:$module,ref.$name"
    }
    & $csc @common /out:AssetHub-CLI-Setup.exe /resource:assethub.exe,cli Setup.cs
    if($LASTEXITCODE){ throw 'CLI installer build failed' }
    & $csc @common /out:AssetHub-Codex-Setup.exe /define:SKILL Setup.cs
    if($LASTEXITCODE){ throw 'Skill installer build failed' }
    if ($WorkBuddyFile) {
        $wb=@($common | Where-Object { $_ -notlike '/resource:*,skill' })
        & $csc @wb /out:AssetHub-WorkBuddy-Setup.exe '/define:SKILL;WORKBUDDY' "/resource:$WorkBuddyFile,skill" Setup.cs
        if($LASTEXITCODE){throw 'WorkBuddy installer build failed'}
    }
} finally {
    Pop-Location
}
