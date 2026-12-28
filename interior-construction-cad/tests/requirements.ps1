$ErrorActionPreference='Stop'
Add-Type -Path (Join-Path $PSScriptRoot '../src/InteriorCad/Requirements.cs')
$rows=[InteriorCad.RequirementParser]::Parse('厨房插座3个，台面上方300毫米；客厅筒灯4盏，顶面分两组，由双联开关控制','brief-1')
if ($rows.Length -ne 2 -or $rows[0].Room -ne '厨房' -or $rows[0].Quantity -ne 3 -or
    $rows[0].HeightMm -ne 300 -or $rows[0].HeightReference -ne '台面上方') { throw 'Socket parsing failed' }
if ($rows[1].ObjectType -ne '筒灯' -or $rows[1].Quantity -ne 4 -or
    $rows[1].Grouping -ne '分两组' -or $rows[1].Connection -ne '由双联开关控制') { throw 'Lighting parsing failed' }
$ambiguous=[InteriorCad.RequirementParser]::Parse('卧室床头两侧各1个插座','brief-2')[0]
if ($null -ne $ambiguous.Quantity -or $ambiguous.Issues.Length -eq 0) { throw 'Ambiguity was not preserved' }
$uncertain=[InteriorCad.RequirementParser]::Parse('厨房插座约3个，台面上方300毫米左右','brief-3')[0]
if ($null -ne $uncertain.Quantity -or $uncertain.Issues.Length -eq 0) { throw 'Uncertain values were accepted' }
$count=[InteriorCad.RequirementParser]::Parse('客厅二十三盏筒灯，顶面','brief-4')[0]
if ($count.Quantity -ne 23) { throw 'Chinese number parsing failed' }
$history=[InteriorCad.RequirementHistory]::new()
$history.Add($rows[0])
$history.Confirm($rows[0].Id)
$edit=[Action[InteriorCad.RequirementDraft]] { param($draft) $draft.Quantity=4 }
$history.Edit($rows[0].Id,$edit)
$versions=$history.Read($rows[0].Id)
if ($versions.Length -ne 3 -or !$versions[1].Confirmed -or $versions[2].Confirmed -or
    $versions[0].Quantity -ne 3 -or $versions[2].Quantity -ne 4 -or $versions[2].Source -ne 'brief-1') {
    throw 'Revision history failed'
}
$restored=[InteriorCad.RequirementHistory]::FromXml($history.ToXml())
$saved=$restored.Read($rows[0].Id)
if ($saved.Length -ne 3 -or !$saved[1].Confirmed -or $saved[2].Quantity -ne 4 -or
    $saved[0].Text -ne $rows[0].Text) { throw 'Requirement history round trip failed' }
Write-Output 'Requirement parsing and revision checks passed'
