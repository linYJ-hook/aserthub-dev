param([string]$Cli='assethub',[switch]$CheckShare,[string]$Report,[string]$SkillRoot=$PSScriptRoot)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$cases=[Collections.Generic.List[object]]::new()
$script:calls=0
function Invoke-Catalog([string[]]$Arguments) {
    $script:calls++
    $out=& $Cli @Arguments --json
    if($LASTEXITCODE){throw "CLI exit $LASTEXITCODE"}
    return ($out|ConvertFrom-Json)
}
function Assert-Case($Condition,$Message) {if(!$Condition){throw $Message}}
function Measure-Case($Name,[scriptblock]$Body){
    $start=$script:calls
    $timer=[Diagnostics.Stopwatch]::StartNew()
    $problem=$null
    try {& $Body |Out-Null} catch {$problem=$_.Exception.Message}
    $cases.Add([pscustomobject]@{name=$Name;passed=(!$problem);ms=$timer.ElapsedMilliseconds;calls=($script:calls-$start);error=$problem})
}
Measure-Case 'core-and-references' {
    $core=Get-Content "$SkillRoot/COMMON.md" -Encoding utf8 -Raw
    Assert-Case ($core.Length -lt 2200 -and $core.Contains('collect') -and $core.Contains('--exclude')) 'missing delivery or continuation policy'
    foreach($name in 'search','outfit','video','similar','same-style','delivery','diagnostics'){
        Assert-Case ($core.Contains("$name.md") -and (Test-Path "$SkillRoot/references/$name.md")) "Missing $name"
    }
    foreach($hostFile in 'assethub/SKILL.md','workbuddy/assethub/SKILL.md'){
        $entry=Get-Content "$SkillRoot/$hostFile" -Encoding utf8 -Raw
        Assert-Case ($entry.Contains('COMMON.md') -and $entry.Contains('references')) $hostFile
    }
}
Measure-Case 'red-shorts-same-product' {
    $r=Invoke-Catalog @('search','--scope','product','--type','image','--composition','单品','--item','短裤','--color','红色','--full')
    Assert-Case ($r.items.Count -gt 0) 'missing red shorts'
    foreach($a in $r.items){
        $p=@($a.frames[0].products)
        Assert-Case ($p.Count -eq 1 -and $p[0].item -eq '短裤' -and $p[0].color -eq '红色') 'mixed product'
    }
}
Measure-Case 'single-autumn-outerwear' {
    $r=Invoke-Catalog @('search','--type','image','--category','外套','--scope','product','--composition','单品','--human','无人物','--item','羽绒服','--full')
    Assert-Case ($r.total -gt 0) 'missing fixture'
    foreach($a in $r.items){Assert-Case ($a.frames[0].products.Count -eq 1 -and $a.frames[0].fields.商品构成 -contains '单品') 'outfit'}
}
Measure-Case 'continue-and-deduplicate' {
    $q=@('search','--type','image','--scope','product','--composition','单品','--item','T恤','--limit','100')
    $before=Invoke-Catalog $q
    $next=Invoke-Catalog ($q+@('--exclude','186','--distinct','product'))
    $style=Invoke-Catalog ($q+@('--exclude','186','--distinct','style'))
    Assert-Case ($before.items.id -contains 178 -and $next.items.id -notcontains 178 -and $next.items.id -notcontains 186 -and $next.items.id -contains 209 -and $style.total -lt $next.total) 'repeat or missed style'
}
Measure-Case 'outfit-independent-items' {
    foreach($pair in @('T恤 米白色','短裤 黑色','运动鞋 白色')){
        $item,$color=$pair.Split(' ')
        $r=Invoke-Catalog @('search','--scope','product','--composition','单品','--type','image','--item',$item,'--color',$color,'--full','--limit','2')
        Assert-Case ($r.total -gt 0) $pair
        foreach($a in $r.items){
            $p=$a.frames[0].products
            Assert-Case ($p.Count -eq 1 -and $p[0].item -eq $item -and ($p[0].color -eq $color -or $p[0].shade -eq $color)) $pair
        }
    }
}
Measure-Case 'same-style' {
    $r=Invoke-Catalog @('search','--same-style','186','--limit','100')
    Assert-Case ($r.items.id -contains 178 -and $r.items.id -notcontains 186) 'style reference'
}
Measure-Case 'mixed-photos-and-five-videos' {
    $ids=@('316','326','321','308','280','329','169','168')
    $argsList=@('collect')+$ids
    if($CheckShare){$argsList+='--check'}
    $r=Invoke-Catalog $argsList
    Assert-Case (($r.items.id -join ',') -eq ($ids -join ',')) 'missing or reordered'
    foreach($a in $r.items){
        Assert-Case ($a.status -eq 'ok' -and (Test-Path -LiteralPath $a.preview) -and $a.link) "missing preview/link #$($a.id)"
        $href=[regex]::Match($a.link,'<([^>]+)>').Groups[1].Value
        Assert-Case ([Uri]::UnescapeDataString($href) -ceq $a.path.Replace('\','/')) "link #$($a.id)"
        if($a.type -eq 'video'){Assert-Case ($null -ne $a.frames[0].seconds) 'no time'}
        if($CheckShare){Assert-Case ($a.access -eq 'readable') 'SMB inaccessible'}
    }
    $script:mixed=$r; $script:sample=$r.items|Where-Object id -eq 329
}
Measure-Case 'LV-outsole' {
    $hit=$script:sample.frames|Where-Object seconds -eq 12
    Assert-Case ($hit.fields.素材用途 -contains '细节展示') 'missing LV outsole sample'
}
Measure-Case 'markdown-link-and-missing-ID' {
    $raw=(& $Cli collect 276 329 276 2147483647 --format markdown) -join [Environment]::NewLine
    $script:calls++
    Assert-Case (!$LASTEXITCODE -and $raw.Contains('weidian_batch_2001_4000/7633406318/images/026.jpg') -and $raw.Contains('12s') -and $raw.Contains('unavailable') -and [regex]::Matches($raw,'!\[#').Count -eq 2) 'Markdown regression'
}
Measure-Case 'delivery-validator' {
    $draft=(& $Cli collect 316 329 --format markdown) -join [Environment]::NewLine
    $script:calls++
    $manifest=[pscustomobject]@{items=@($script:mixed.items|Where-Object {$_.id -in 316,329})}
    $validator=Join-Path $PSScriptRoot 'check-delivery.ps1'
    $script:quality=& $validator -Markdown $draft -Manifest $manifest
    Assert-Case $script:quality.passed ($script:quality.issues -join ',')
    $broken=$draft.Replace('asset-329-preview','bad-preview').Replace('IMG_5186.HEIC','wrong.heic')
    $bad=& $validator -Markdown $broken -Manifest $manifest
    Assert-Case (!$bad.passed -and $bad.issues.Count -eq 2) 'missed missing preview or wrong link'
}

$summary=[pscustomobject]@{quality=$script:quality;cases=$cases.ToArray();passed=@($cases|Where-Object passed).Count;total=$cases.Count;calls=$script:calls;ms=($cases|Measure-Object ms -Sum).Sum;checkedShare=[bool]$CheckShare}
if($Report){$summary|ConvertTo-Json -Depth 5|Set-Content -Encoding utf8 -LiteralPath $Report}
$summary|ConvertTo-Json -Depth 5 -Compress
if($summary.passed -ne $summary.total){exit 1}

