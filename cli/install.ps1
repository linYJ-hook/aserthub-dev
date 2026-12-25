$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313'
$scripts = Join-Path $root 'Scripts'
if (!(Test-Path -LiteralPath "$root\python.exe")) { throw 'Install Python 3.13 for this user first' }
$files = @('assethub.cmd','assethub.py','assethub.settings.json')
foreach ($name in $files) {
    $file = Join-Path $PSScriptRoot $name
    $dest = Join-Path $scripts $name
    if (!(Test-Path -LiteralPath $file)) { throw "Missing $name" }
    if ((Test-Path -LiteralPath $dest) -and $name -ne 'assethub.settings.json') {
        $hash = (Get-FileHash -LiteralPath $dest).Hash
        if ($hash -ne (Get-FileHash -LiteralPath $file).Hash -and !($name -eq 'assethub.py' -and $hash -eq 'FB6BB05A7E9B39F542DFC088779275CB70AF21D8A8004F7B461E1906F58A0772')) { throw "Different file exists at $dest" }
    }
}
New-Item -ItemType Directory -Force -Path $scripts | Out-Null
foreach ($name in $files) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination $scripts -Force
}
& "$scripts\assethub.cmd" health --json
exit $LASTEXITCODE
