param([string]$AcadDir = 'F:\AutoCAD 2024')
$ErrorActionPreference = 'Stop'
$framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$sdkRoot = Join-Path $env:ProgramFiles 'dotnet\sdk'
$sdk = Get-ChildItem -LiteralPath $sdkRoot -Directory | Sort-Object { [version]($_.Name -replace '-.*$','') } -Descending | Select-Object -First 1
$compiler = Join-Path $sdk.FullName 'Roslyn\bincore\csc.dll'
$output = Join-Path $PSScriptRoot 'artifacts'
New-Item -ItemType Directory -Path $output -Force | Out-Null
$references = @('mscorlib.dll','System.dll','System.Core.dll','System.Drawing.dll','System.Windows.Forms.dll','System.Xml.dll') | ForEach-Object { Join-Path $framework $_ }
$references += @('accoremgd.dll','acdbmgd.dll','acmgd.dll') | ForEach-Object { Join-Path $AcadDir $_ }
$arguments = @('/nologo','/noconfig','/nostdlib+','/target:library','/langversion:7.3',('/out:' + (Join-Path $output 'InteriorCad.dll')))
$arguments += $references | ForEach-Object { '/reference:' + $_ }
$arguments += Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'src\InteriorCad') -Filter '*.cs' | ForEach-Object FullName
& dotnet $compiler @arguments
if ($LASTEXITCODE -ne 0) { throw "Compilation failed: $LASTEXITCODE" }
