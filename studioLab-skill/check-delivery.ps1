# Compare an actual reply (or a generated draft) with the original collect JSON.
param([Parameter(Mandatory=$true)][string]$Markdown,[Parameter(Mandatory=$true)]$Manifest)
$photos=0;$videos=0;$imageHits=0;$frameHits=0;$links=0;$available=0
$issues=@()
$embedded=@([regex]::Matches($Markdown,'!\[[^\]\r\n]*\]\((?:<([^>]+)>|([^\)\r\n]+))\)')|ForEach-Object {
    [Uri]::UnescapeDataString($_.Groups[1].Value+$_.Groups[2].Value).Replace('\','/')
})
$targets=@([regex]::Matches($Markdown,'(?<!!)\[(?:\\.|[^\]\\\r\n])*\]\((?:<([^>]+)>|([^)\r\n]+))\)')|ForEach-Object {
    [Uri]::UnescapeDataString($_.Groups[1].Value+$_.Groups[2].Value).Replace('\','/')
})
foreach($row in $Manifest.items){
    $id=$row.id
    if($Markdown -notmatch "#$id(?![0-9])"){$issues+="missing ID #$id"}
    if($row.status -eq 'ok'){
        $available++
        if($targets -ccontains $row.path.Replace('\','/')){$links++}else{$issues+="missing link #$id"}
    }
    if(!$row.preview){$issues+="preview unavailable #$id";continue}
    $shown=$embedded -ccontains $row.preview.Replace('\','/')
    if($row.type -eq 'video'){
        $videos++
        if($shown){$frameHits++}else{$issues+="missing filmstrip #$id"}
    }else{
        $photos++
        if($shown){$imageHits++}else{$issues+="missing image #$id"}
    }
}
[pscustomobject]@{passed=($issues.Count -eq 0 -and $Manifest.items.Count -gt 0);photos="$imageHits/$photos";videos="$frameHits/$videos";links="$links/$available";issues=$issues}
