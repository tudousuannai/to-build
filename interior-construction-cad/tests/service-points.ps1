$ErrorActionPreference='Stop'
$src=Join-Path $PSScriptRoot '../src/InteriorCad'
Add-Type -Path @((Join-Path $src 'FloorLayout.cs'),(Join-Path $src 'ServicePoints.cs'))
$r=[InteriorCad.ServiceRequirement]::new()
$r.Id='socket-1'; $r.RoomId='kitchen'; $r.Kind=[InteriorCad.ServiceKind]::Power
$r.Quantity=1; $r.HeightMm=1100; $r.HeightReference='完成地面'; $r.Purpose='台面设备'
$r.Source='brief-v1'; $r.Confirmed=$true
$p=[InteriorCad.ServicePosition]::new()
$p.Id='P1'; $p.Position=[InteriorCad.FloorPoint]::new(100,200); $p.Source='furniture-v1'; $p.Confirmed=$true
$plan=[InteriorCad.ServicePoints]::Plan($r,@($p))
if ($plan.Issues.Length -ne 0 -or $plan.Positions.Length -ne 1 -or $plan.HeightMm -ne 1100) { throw 'Electrical plan failed' }
$r.HeightReference='台面上方'; $r.Quantity=2
if ([InteriorCad.ServicePoints]::Plan($r,@($p)).Issues.Length -lt 2) { throw 'Electrical mismatch accepted' }
$r.Kind=[InteriorCad.ServiceKind]::Drain; $r.HeightReference='完成地面'; $r.Quantity=1
if ([InteriorCad.ServicePoints]::Plan($r,@($p)).Issues.Length -ne 0) { throw 'Drain plan failed' }
$p.Confirmed=$false
if ([InteriorCad.ServicePoints]::Plan($r,@($p)).Positions.Length -ne 0) { throw 'Suggested position accepted' }
$r.Confirmed=$false
if ([InteriorCad.ServicePoints]::Plan($r,@($p)).Issues.Length -eq 0) { throw 'Unconfirmed requirement accepted' }
Write-Output 'Service point checks passed'
