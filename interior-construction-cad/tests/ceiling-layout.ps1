$ErrorActionPreference='Stop'
$src=Join-Path $PSScriptRoot '../src/InteriorCad'
Add-Type -Path @((Join-Path $src 'FloorLayout.cs'),(Join-Path $src 'CeilingLayout.cs'))
$zone=[InteriorCad.CeilingZone]::new()
$zone.Id='ceiling-1'; $zone.RoomId='room-1'; $zone.BoundarySource='room-v1'; $zone.BoundaryConfirmed=$true
$zone.Boundary=@([InteriorCad.FloorPoint]::new(0,0),[InteriorCad.FloorPoint]::new(4000,0),[InteriorCad.FloorPoint]::new(4000,3000),[InteriorCad.FloorPoint]::new(0,3000))
$zone.RuleSource='rule-v1'; $zone.RuleConfirmed=$true; $zone.Shape='平顶'; $zone.ElevationMm=2600; $zone.Datum='project-zero'
$zone.RequiredBeamClearanceMm=50; $zone.BeamCoverageConfirmed=$true; $zone.BeamCoverageSource='survey-v1'
$beam=[InteriorCad.CeilingBeamLimit]::new(); $beam.Id='B1'; $beam.UndersideElevationMm=2650
$beam.Datum='project-zero'; $beam.Source='survey-B1'; $beam.Confirmed=$true; $zone.Beams=@($beam)
$plan=[InteriorCad.CeilingLayout]::Plan($zone)
if (!$plan.Ready -or $plan.ElevationMm -ne 2600 -or $plan.Boundary.Length -ne 4) { throw 'Confirmed ceiling failed' }
$beam.UndersideElevationMm=2649
if ([InteriorCad.CeilingLayout]::Plan($zone).Ready) { throw 'Beam conflict accepted' }
$beam.UndersideElevationMm=2800; $beam.Datum='other'
if ([InteriorCad.CeilingLayout]::Plan($zone).Ready) { throw 'Mismatched datum accepted' }
$zone.BeamCoverageConfirmed=$false; $zone.RuleConfirmed=$false
$pending=[InteriorCad.CeilingLayout]::Plan($zone)
if ($pending.Ready -or $null -ne $pending.ElevationMm -or $pending.Issues.Length -lt 2) { throw 'Missing evidence accepted' }
Write-Output 'Ceiling layout checks passed'
