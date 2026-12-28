using System;
using System.Collections.Generic;
using System.Linq;

namespace InteriorCad
{
    public sealed class SwitchGroup
    {
        public string Id { get; set; }
        public string[] LightIds { get; set; }
        public string[] SwitchIds { get; set; }
        public int? RequiredSwitchCount { get; set; }
        public string Source { get; set; }
        public bool Confirmed { get; set; }
    }

    public sealed class SwitchLink
    {
        public string GroupId { get; internal set; }
        public string LightId { get; internal set; }
        public string[] SwitchIds { get; internal set; }
    }

    public sealed class SwitchReview
    {
        public SwitchLink[] Links { get; internal set; }
        public string[] Issues { get; internal set; }
    }

    public static class SwitchGroups
    {
        public static SwitchReview Review(LightLocation[] lights, string[] knownSwitchIds, SwitchGroup[] groups)
        {
            var issues=new List<string>(); var links=new List<SwitchLink>();
            var known=new HashSet<string>((knownSwitchIds ?? new string[0]).Where(s=>!string.IsNullOrWhiteSpace(s)),StringComparer.Ordinal);
            var lightMap=new Dictionary<string,LightLocation>(StringComparer.Ordinal);
            foreach (var l in lights ?? new LightLocation[0])
            {
                if (l==null || string.IsNullOrWhiteSpace(l.Id) || lightMap.ContainsKey(l.Id))
                { issues.Add("灯具编号无效或重复"); continue; }
                lightMap.Add(l.Id,l);
            }
            var groupIds=new HashSet<string>(StringComparer.Ordinal); var usedLights=new HashSet<string>(StringComparer.Ordinal);
            foreach (var g in groups ?? new SwitchGroup[0])
            {
                if (g==null || string.IsNullOrWhiteSpace(g.Id) || !groupIds.Add(g.Id))
                { issues.Add("控制组编号无效或重复"); continue; }
                if (!g.Confirmed || string.IsNullOrWhiteSpace(g.Source) || !g.RequiredSwitchCount.HasValue ||
                    g.RequiredSwitchCount.Value<1 || g.SwitchIds==null || g.SwitchIds.Length!=g.RequiredSwitchCount.Value ||
                    g.SwitchIds.Distinct(StringComparer.Ordinal).Count()!=g.SwitchIds.Length ||
                    g.SwitchIds.Any(s=>string.IsNullOrWhiteSpace(s) || !known.Contains(s)) ||
                    g.LightIds==null || g.LightIds.Length==0)
                { issues.Add("控制关系或开关数量待确认："+g.Id); continue; }
                foreach (var id in g.LightIds)
                {
                    LightLocation light;
                    if (string.IsNullOrWhiteSpace(id) || !lightMap.TryGetValue(id,out light) || !light.Confirmed ||
                        light.ControlGroup!=g.Id || !usedLights.Add(id))
                    { issues.Add("灯具分组缺失或冲突："+g.Id+"/"+id); continue; }
                    links.Add(new SwitchLink { GroupId=g.Id, LightId=id, SwitchIds=(string[])g.SwitchIds.Clone() });
                }
            }
            foreach (var l in lightMap.Values)
                if (!usedLights.Contains(l.Id)) issues.Add("灯具控制关系待确认："+l.Id);
            return new SwitchReview { Links=links.ToArray(), Issues=issues.ToArray() };
        }
    }
}
