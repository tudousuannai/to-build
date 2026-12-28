$ErrorActionPreference='Stop'
Add-Type -Path @((Join-Path $PSScriptRoot '../src/InteriorCad/Requirements.cs'),
                 (Join-Path $PSScriptRoot '../src/InteriorCad/RequirementRules.cs'))
$draft=[InteriorCad.RequirementParser]::Parse('厨房插座3个，台面上方300毫米','brief')[0]
$rules=[InteriorCad.DesignRuleSet]::new()
$rules.Version='v1'
$rule=[InteriorCad.DesignRule]::new()
$rule.Id='R1'; $rule.Source='synthetic'; $rule.Scope='project'; $rule.ProjectId='P1'
$rule.ObjectType='插座'; $rule.Room='厨房'; $rule.Location='门边'
$rule.HeightMm=450; $rule.HeightReference='台面上方'; $rule.Confirmed=$true
$rules.Rules.Add($rule)
$result=[InteriorCad.RequirementRules]::Evaluate($draft,$rules,'P1',320,'台面上方')
if ($result.HeightMm -ne 300 -or $result.Location -ne '台面上方' -or
    $result.MeasuredHeightMm -ne 320 -or $result.Issues -notcontains '高度与实测冲突，需核对基准和数值') {
    throw 'Explicit requirements or measurement conflict failed'
}
$missing=[InteriorCad.RequirementParser]::Parse('厨房插座3个','brief2')[0]
$result=[InteriorCad.RequirementRules]::Evaluate($missing,$rules,'P1')
if ($result.HeightMm -ne 450 -or $result.Location -ne '门边') { throw 'Project rule missing' }
try { [InteriorCad.RequirementRules]::Decide($result,$true,'reviewer') | Out-Null; throw 'Unresolved suggestion accepted' }
catch { if ($_.Exception.ToString() -notmatch 'InvalidOperationException') { throw } }
$history=[InteriorCad.RequirementHistory]::new()
$history.Add($draft); $history.Confirm($draft.Id)
$confirmed=$history.Read($draft.Id)[1]
$ready=[InteriorCad.RequirementRules]::Evaluate($confirmed,$rules,'P1')
$decision=[InteriorCad.RequirementRules]::Decide($ready,$true,'reviewer')
if (!$decision.Accepted -or $decision.RuleVersion -ne 'v1') { throw 'Review decision failed' }
if (!$decision.IsCurrent($confirmed,$rules)) { throw 'Current review rejected' }
if ($decision.IsCurrent($confirmed,$rules,320,'台面上方')) { throw 'Changed measurement reused old review' }
$rule.Location='changed'
if ($decision.IsCurrent($confirmed,$rules)) { throw 'Changed rule reused old review' }
$rule.Location='门边'
$history.Edit($draft.Id,[Action[InteriorCad.RequirementDraft]] { param($d) $d.Quantity=5 })
$new=$history.Read($draft.Id)[2]
if ($decision.IsCurrent($new,$rules)) { throw 'Stale review decision accepted' }
$result=[InteriorCad.RequirementRules]::Evaluate($missing,$rules,'P2')
if ($null -ne $result.HeightMm -or $null -ne $result.Location) { throw 'Project rule leaked' }
$rule.Confirmed=$false
$result=[InteriorCad.RequirementRules]::Evaluate($missing,$rules,'P1')
if ($null -ne $result.HeightMm) { throw 'Unconfirmed rule applied' }
$path=Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString('N')+'.xml')
try {
    $rules.SaveNew($path)
    $loaded=[InteriorCad.DesignRuleSet]::Load($path)
    if ($loaded.Version -ne 'v1' -or $loaded.Rules.Count -ne 1) { throw 'Rule round trip failed' }
    try { $rules.SaveNew($path); throw 'Existing version overwritten' }
    catch { if ($_.Exception.ToString() -notmatch 'IOException') { throw } }
} finally { if ([IO.File]::Exists($path)) { [IO.File]::Delete($path) } }
Write-Output 'Requirement rule checks passed'
