$ErrorActionPreference='Stop'
Add-Type -Path (Join-Path $PSScriptRoot '../src/InteriorCad/GenerationReview.cs')
function stamp($id,$hash) { [InteriorCad.ManagedStamp]::new($id,'sheet-1',$hash) }
$old=@((stamp 'A' 'a1'),(stamp 'B' 'b1'),(stamp 'C' 'c1'),(stamp 'D' 'd1'))
$current=@((stamp 'A' 'manual'),(stamp 'B' 'b1'),(stamp 'C' 'c1'))
$proposed=@((stamp 'A' 'a2'),(stamp 'B' 'b2'),(stamp 'D' 'd1'),(stamp 'E' 'e1'))
$plan=[InteriorCad.GenerationReview]::Plan($old,$current,$proposed)
$actions=@{}; foreach ($row in $plan) { $actions[$row.Id]=$row.Action }
if ($actions.A -ne 'conflict' -or $actions.B -ne 'replace' -or $actions.C -ne 'remove' -or
    $actions.D -ne 'keep' -or $actions.E -ne 'create') { throw 'Three way plan failed' }
$choice=[InteriorCad.GenerationReview]::Decide($plan[0],'keep','reviewer')
if (![InteriorCad.GenerationReview]::IsCurrent($choice,$plan[0])) { throw 'Current choice rejected' }
$changed=[InteriorCad.GenerationReview]::Plan($old,@((stamp 'A' 'another')), $proposed)
if ([InteriorCad.GenerationReview]::IsCurrent($choice,$changed[0])) { throw 'Stale choice accepted' }
$path=Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString('N')+'.xml')
try {
    [InteriorCad.GenerationAudit]::SaveNew($path,'v2','v1','input2','rules1',$plan,@($choice))
    $loaded=[InteriorCad.GenerationAudit]::Load($path)
    if ($loaded.Parent -ne 'v1' -or $loaded.Changes.Length -ne 5 -or $loaded.Choices.Length -ne 1 -or
        ![InteriorCad.GenerationReview]::IsCurrent($loaded.Choices[0],$plan[0])) { throw 'Audit round trip failed' }
    try { [InteriorCad.GenerationAudit]::SaveNew($path,'v2','v1','input2','rules1',$plan,@($choice)); throw 'Audit overwritten' }
    catch { if ($_.Exception.ToString() -notmatch 'IOException') { throw } }
} finally { if ([IO.File]::Exists($path)) { [IO.File]::Delete($path) } }
Write-Output 'Generation review checks passed'
