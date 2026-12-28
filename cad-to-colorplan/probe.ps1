param([string]$Console = 'F:\AutoCAD 2024\accoreconsole.exe')
$ErrorActionPreference = 'Stop'
$dir = Join-Path $PSScriptRoot ("local\probe-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $dir | Out-Null
Copy-Item -LiteralPath "$PSScriptRoot\registered.scr" -Destination $dir
Push-Location $dir
try {
    & $Console /isolate ColorPlanProbe "$dir\profile" /s "$dir\registered.scr" *> isolated.log
    if ($LASTEXITCODE -ne 0 -or !(Test-Path boundary.png)) {throw "Check $dir\isolated.log"}
    Write-Output $dir
} finally { Pop-Location }
