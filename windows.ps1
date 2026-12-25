# Windows PowerShell 5.1 or PowerShell 7
param([ValidateSet('start','stop')][string]$Action = 'start')
$ErrorActionPreference = 'Stop'
$data = Join-Path $env:LOCALAPPDATA 'AssetHub'
$state = "$data\assethub-ingest\ai"
$logs = "$data\logs"
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'

function Get-AssetProcess($name) {
    $file = "$logs\$name.pid"
    if (Test-Path $file) {
        $record = Get-Content $file -Raw | ConvertFrom-Json
        $process = Get-Process -Id $record.id -ErrorAction SilentlyContinue
        if ($process -and $process.StartTime.Ticks -eq $record.ticks) { return $process }
    }
}

function Start-AssetProcess($name, $directory, $exe, $arguments) {
    if (Get-AssetProcess $name) { return }
    $process = Start-Process -WindowStyle Hidden -WorkingDirectory $directory -FilePath $exe -ArgumentList $arguments -PassThru -RedirectStandardError "$logs\$name.err.log" -RedirectStandardOutput "$logs\$name.out.log"
    @{id=$process.Id; ticks=$process.StartTime.Ticks} | ConvertTo-Json | Set-Content "$logs\$name.pid"
}

function Wait-AssetEndpoint($url) {
    for ($i=0; $i -lt 35; $i++) {
        try { return Invoke-RestMethod $url -TimeoutSec 2 -UseBasicParsing }
        catch { Start-Sleep -Milliseconds 800 }
    }
    throw "Unavailable $url. See $logs"
}

$queues = 'control','analysis','index','importer'
if ($Action -eq 'stop') {
    foreach ($name in @('beat','web','api','gateway') + $queues + @('qdrant','redis')) {
        $process = Get-AssetProcess $name
        if ($process) {
            taskkill.exe /PID $process.Id /T /F | Out-Null
            if ($LASTEXITCODE) { throw "Failed to stop $name" }
            $process.WaitForExit()
        }
    }
    return
}

if (!(Test-Path "$data\assethub-native.json")) { throw "Missing $data\assethub-native.json" }
$installers = Join-Path $PSScriptRoot 'cli\windows'
$skills = Join-Path $PSScriptRoot 'skills'
foreach ($package in 'CLI','Codex','WorkBuddy') {
    if (!(Test-Path "$installers\AssetHub-$package-Setup.exe" -PathType Leaf)) {
        Push-Location $installers
        try {
            & "$installers\build.ps1" -SkillFile "$skills\assethub\SKILL.md" -WorkBuddyFile "$skills\workbuddy\assethub\SKILL.md" -CommonFile "$skills\COMMON.md"
        } finally { Pop-Location }
        break
    }
}
foreach ($folder in $logs,"$state\inbox","$data\assethub-native\media","$data\broker","$data\vector") {
    New-Item -ItemType Directory -Force $folder | Out-Null
}
foreach ($file in @("$state\redis-password")) {
    if (!(Test-Path $file)) {
        $bytes = New-Object byte[] 32
        $generator = [Security.Cryptography.RandomNumberGenerator]::Create()
        try { $generator.GetBytes($bytes) } finally { $generator.Dispose() }
        [BitConverter]::ToString($bytes).Replace('-','') | Set-Content $file -NoNewline -Encoding ascii
    }
}
function Find-AssetTool($folder, $name) {
    $tool = Get-ChildItem "$data\$folder" -Recurse -Filter $name -File -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($tool) { return $tool.FullName }
    return (Get-Command $name -CommandType Application -ErrorAction Stop).Source
}
$redis = Find-AssetTool redis redis-server.exe
$qdrant = Find-AssetTool qdrant qdrant.exe
$magick = Split-Path (Find-AssetTool magick magick.exe)
$exif = Split-Path (Find-AssetTool exiftool exiftool.exe)
$env:PATH = "$magick;$exif;$env:PATH"
$env:PYTHONUTF8 = '1'
Get-Command ffmpeg.exe,ffprobe.exe | Out-Null
if (!(Get-AssetProcess web) -and !(Get-AssetProcess api) -and !(Get-AssetProcess gateway)) {
    uv sync --project $PSScriptRoot --frozen --python 3.12
    if ($LASTEXITCODE) { throw 'Shared Python environment sync failed' }
}
if (!(Test-Path $python)) { throw "Missing shared interpreter $python" }
if (!(Get-AssetProcess redis)) {
    $password = Get-Content "$state\redis-password"
    "bind 127.0.0.1","port 16379","appendonly yes","requirepass $password" | Set-Content "$data\broker\redis.conf" -Encoding ascii
    Start-AssetProcess redis "$data\broker" $redis 'redis.conf'
}
$env:QDRANT__SERVICE__HOST = '127.0.0.1'
$env:QDRANT__TELEMETRY_DISABLED = 'true'
Start-AssetProcess qdrant "$data\vector" $qdrant '--disable-telemetry'
$collections = Wait-AssetEndpoint 'http://127.0.0.1:6333/collections'
if ('assethub_native_v1' -notin $collections.result.collections.name) {
    Invoke-RestMethod 'http://127.0.0.1:6333/collections/assethub_native_v1' -UseBasicParsing -Method Put -ContentType application/json -Body '{"vectors":{"visual":{"size":1024,"distance":"Cosine"}}}' | Out-Null
}
& $python -m assethub_backend.maintenance.migrate_search
if ($LASTEXITCODE) { throw 'Search schema migration failed' }
& $python -c "from assethub_backend.queue import job_service, batches, celery_tasks; from assethub_backend.catalog import search_index; from assethub_backend.ingest import ingress; job_service.init(recover=False); batches.init(); search_index.backfill(); celery_tasks.broker().ping(); ingress.recover()"
if ($LASTEXITCODE) { throw 'Database or broker initialization failed' }
foreach ($queue in $queues) {
    $pool = if ($queue -eq 'control') { '--pool=solo --concurrency=1' }
            elseif ($queue -eq 'importer') { '--pool=threads --concurrency=9' }
            else { '--pool=threads --concurrency=8' }
    Start-AssetProcess $queue $PSScriptRoot $python "-m celery -A assethub_backend.queue.celery_tasks:app worker -n $queue@%h -Q $queue $pool --without-mingle --without-gossip --loglevel=WARNING"
}
Start-AssetProcess beat $PSScriptRoot $python "-m celery -A assethub_backend.queue.celery_tasks:app beat --schedule ""$state\beat.db"" --loglevel=WARNING"
Start-AssetProcess web $PSScriptRoot $python '-m uvicorn assethub_backend.http.app:api --host 127.0.0.1 --port 8282 --no-proxy-headers --no-access-log'
Start-AssetProcess api $PSScriptRoot $python '-m uvicorn assethub_backend.http.app:api --host 127.0.0.1 --port 8788 --no-proxy-headers --no-access-log'
Wait-AssetEndpoint 'http://127.0.0.1:8282/health'
Wait-AssetEndpoint 'http://127.0.0.1:8788/health'
Write-Output 'http://127.0.0.1:8282/library'
