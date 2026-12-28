$ErrorActionPreference = 'Stop'
Add-Type -Path (Join-Path $PSScriptRoot '../src/InteriorCad/WallTolerance.cs')
$a = [InteriorCad.WallBox]::new(0,0,4000,200)
$near = [InteriorCad.WallBox]::new(0,0,4000.5,200)
$far = [InteriorCad.WallBox]::new(0,0,4000.5001,200)
$touch = [InteriorCad.WallBox]::new(4000,0,8000,200)
$matches = [InteriorCad.WallTolerance]::Candidates(@($a), @($near,$far,$touch), 0.5)
if ($matches.Length -ne 1 -or $matches[0].Length -ne 1 -or $matches[0][0] -ne 0) {
    throw 'Tolerance boundary or overlap comparison failed'
}
$matches = [InteriorCad.WallTolerance]::Candidates(@($a), @($a,$near), 0.5)
if ($matches[0].Length -ne 2) { throw 'Ambiguous candidates were lost' }
$matches = [InteriorCad.WallTolerance]::Candidates(@($a), @($near), 0)
if ($matches[0].Length -ne 0) { throw 'Zero tolerance accepted a changed rectangle' }
$pairs = [InteriorCad.WallTolerance]::IsolatedPairs(@($a), @($near), 0.5)
if ($pairs[0] -ne 0) { throw 'Unique isolated pair was rejected' }
$pairs = [InteriorCad.WallTolerance]::IsolatedPairs(@($a), @($a,$near), 0.5)
if ($pairs[0] -ne -1) { throw 'Ambiguous pair was accepted' }
$overlap = [InteriorCad.WallBox]::new(1000,0,1200,200)
$pairs = [InteriorCad.WallTolerance]::IsolatedPairs(@($a,$overlap), @($near), 0.5)
if ($pairs[0] -ne -1) { throw 'Overlapping wall was accepted' }
try { [InteriorCad.WallTolerance]::Candidates(@($a), @($a), -1) | Out-Null; throw 'Negative tolerance accepted' }
catch { if ($_.Exception.ToString() -notmatch 'ArgumentOutOfRangeException') { throw } }
Write-Output 'Wall tolerance checks passed'
