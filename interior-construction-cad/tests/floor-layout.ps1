$ErrorActionPreference='Stop'
Add-Type -Path (Join-Path $PSScriptRoot '../src/InteriorCad/FloorLayout.cs')
$zone=[InteriorCad.FloorZone]::new()
$zone.Id='zone-1'; $zone.RoomId='room-1'; $zone.BoundarySource='synthetic-room-v1'; $zone.BoundaryConfirmed=$true
$zone.Boundary=@([InteriorCad.FloorPoint]::new(0,0),[InteriorCad.FloorPoint]::new(4000,0),[InteriorCad.FloorPoint]::new(4000,3000),[InteriorCad.FloorPoint]::new(0,3000))
$zone.RuleSource='synthetic-rule-v1'; $zone.RuleConfirmed=$true; $zone.MaterialCode='F01'; $zone.DirectionDegrees=450
$zone.DirectionOrigin=[InteriorCad.FloorPoint]::new(0,0)
$plan=[InteriorCad.FloorLayout]::Plan($zone)
if ($plan.Issues.Length -ne 0 -or $plan.MaterialCode -ne 'F01' -or $plan.DirectionDegrees -ne 90 -or
    $plan.LabelPoint.X -ne 2000 -or $plan.LabelPoint.Y -ne 1500) { throw 'Confirmed floor plan failed' }
$zone.MaterialCode=$null; $zone.RuleConfirmed=$false
$pending=[InteriorCad.FloorLayout]::Plan($zone)
if ($null -ne $pending.MaterialCode -or $null -ne $pending.DirectionDegrees -or $pending.Issues.Length -eq 0) { throw 'Unconfirmed rule accepted' }
$zone.Boundary=@([InteriorCad.FloorPoint]::new(0,0),[InteriorCad.FloorPoint]::new(4,4),[InteriorCad.FloorPoint]::new(0,4),[InteriorCad.FloorPoint]::new(4,0))
$invalid=[InteriorCad.FloorLayout]::Plan($zone)
if ($null -ne $invalid.Boundary -or $null -ne $invalid.LabelPoint) { throw 'Crossing boundary accepted' }
Write-Output 'Floor layout checks passed'
