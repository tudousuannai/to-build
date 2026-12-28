param([Parameter(Mandatory)][string]$Probe, [string]$Console='F:\AutoCAD 2024\accoreconsole.exe')
$ErrorActionPreference = 'Stop'
if ($Probe -notmatch '^probe-[0-9a-f-]{36}$') {throw 'Expected a synthetic probe folder name'}
$base = Join-Path $PSScriptRoot "local\$Probe"
$source = Join-Path $base 'Drawing1.dwg'
$hash = (Get-FileHash -LiteralPath $source).Hash
$dir = Join-Path $base ("repeat-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $dir | Out-Null
Copy-Item -LiteralPath $source -Destination "$dir\copy.dwg"
$script = Get-Content -LiteralPath "$PSScriptRoot\registered.scr"
$start = [array]::IndexOf($script,'(command "_.ZOOM" "_W" ''(-5 -5) ''(165 105))')
if ($start -lt 0) {throw 'Missing zoom command'}
Set-Content -Encoding ascii "$dir\export.scr" -Value ($script[$start..($script.Length-1)])
Push-Location $dir
try {
    & $Console /isolate ColorPlanProbe "$dir\profile" /i "$dir\copy.dwg" /s "$dir\export.scr" *> isolated.log
    if ($LASTEXITCODE -ne 0 -or !(Test-Path boundary.png)) {throw "Check $dir\isolated.log"}
    Write-Output $dir
} finally {
    Pop-Location
    if ((Get-FileHash -LiteralPath $source).Hash -ne $hash) {throw 'Source hash changed'}
}
