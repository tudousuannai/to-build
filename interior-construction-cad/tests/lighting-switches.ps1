$ErrorActionPreference='Stop'
$src=Join-Path $PSScriptRoot '../src/InteriorCad'
Add-Type -Path @((Join-Path $src 'FloorLayout.cs'),(Join-Path $src 'CeilingLayout.cs'),(Join-Path $src 'LightingLayout.cs'),(Join-Path $src 'SwitchGroups.cs'))
$z=[InteriorCad.CeilingZone]::new()
$z.Id='C'; $z.RoomId='R'; $z.BoundarySource='room'; $z.BoundaryConfirmed=$true
$z.Boundary=@([InteriorCad.FloorPoint]::new(0,0),[InteriorCad.FloorPoint]::new(100,0),[InteriorCad.FloorPoint]::new(100,100),[InteriorCad.FloorPoint]::new(0,100))
$z.RuleSource='rule'; $z.RuleConfirmed=$true; $z.Shape='flat'; $z.ElevationMm=2600; $z.Datum='zero'
$z.RequiredBeamClearanceMm=0; $z.BeamCoverageConfirmed=$true; $z.BeamCoverageSource='survey'
$z.Beams=@()
$ceiling=[InteriorCad.CeilingLayout]::Plan($z)
$l=[InteriorCad.LightLocation]::new()
$l.Id='L1'; $l.Position=[InteriorCad.FloorPoint]::new(20,20); $l.Source='brief'
$l.Confirmed=$true; $l.Explicit=$true; $l.ControlGroup='G'
$review=[InteriorCad.LightingLayout]::Review($ceiling,@($l),@(),$true)
if ($review.Issues.Length -ne 0 -or $review.Locations.Length -ne 1) { throw 'Light review failed' }
$o=[InteriorCad.LightObstacle]::new(); $o.Id='cabinet'; $o.Boundary=$z.Boundary
if ([InteriorCad.LightingLayout]::Review($ceiling,@($l),@($o),$true).Issues.Length -eq 0) { throw 'Collision missed' }
$g=[InteriorCad.SwitchGroup]::new()
$g.Id='G'; $g.LightIds=@('L1'); $g.SwitchIds=@('S1','S2'); $g.RequiredSwitchCount=2; $g.Source='brief'; $g.Confirmed=$true
$links=[InteriorCad.SwitchGroups]::Review(@($l),@('S1','S2'),@($g))
if ($links.Issues.Length -ne 0 -or $links.Links.Length -ne 1 -or $links.Links[0].SwitchIds.Length -ne 2) { throw 'Two-way group failed' }
$g.SwitchIds=@('S1')
$missing=[InteriorCad.SwitchGroups]::Review(@($l),@('S1'),@($g))
if ($missing.Issues.Length -eq 0 -or $missing.Links.Length -ne 0) { throw 'Missing switch accepted' }
Write-Output 'Lighting and switch checks passed'
