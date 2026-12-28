using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Xml;
using System.Xml.Serialization;

namespace InteriorCad
{
    public sealed class DesignRule
    {
        public string Id { get; set; }
        public string Source { get; set; }
        public string Scope { get; set; }
        public string ProjectId { get; set; }
        public string Room { get; set; }
        public string ObjectType { get; set; }
        public string Location { get; set; }
        public double? HeightMm { get; set; }
        public string HeightReference { get; set; }
        public bool Confirmed { get; set; }
    }

    public sealed class DesignRuleSet
    {
        public string Version { get; set; }
        public List<DesignRule> Rules { get; set; } = new List<DesignRule>();

        public void SaveNew(string path)
        {
            string temp=Path.Combine(Path.GetDirectoryName(Path.GetFullPath(path)),Guid.NewGuid().ToString("N")+".tmp");
            try
            {
                using (var stream=new FileStream(temp,FileMode.CreateNew,FileAccess.Write,FileShare.None))
                    new XmlSerializer(typeof(DesignRuleSet)).Serialize(stream,this);
                File.Move(temp,path);
            }
            finally { if (File.Exists(temp)) File.Delete(temp); }
        }

        public static DesignRuleSet Load(string path)
        {
            using (var reader=XmlReader.Create(path,new XmlReaderSettings { DtdProcessing=DtdProcessing.Prohibit, XmlResolver=null }))
                return (DesignRuleSet)new XmlSerializer(typeof(DesignRuleSet)).Deserialize(reader);
        }
    }

    public sealed class RuleSuggestion
    {
        public string Location { get; internal set; }
        public double? HeightMm { get; internal set; }
        public string HeightReference { get; internal set; }
        public string[] Sources { get; internal set; }
        public string[] Issues { get; internal set; }
        public string[] AffectedDrawings { get; internal set; }
        public string RuleVersion { get; internal set; }
        public double? MeasuredHeightMm { get; internal set; }
        public string MeasuredReference { get; internal set; }
        public string RequirementId { get; internal set; }
        public int RequirementVersion { get; internal set; }
        internal string Fingerprint { get; set; }
        public bool Confirmed => false;
    }

    public sealed class RuleDecision
    {
        public bool Accepted { get; internal set; }
        public string Reviewer { get; internal set; }
        public string RuleVersion { get; internal set; }
        public string Location { get; internal set; }
        public double? HeightMm { get; internal set; }
        public string HeightReference { get; internal set; }
        public string[] Sources { get; internal set; }
        public string RequirementId { get; internal set; }
        public int RequirementVersion { get; internal set; }
        internal string Fingerprint { get; set; }

        public bool IsCurrent(RequirementDraft draft, DesignRuleSet rules, double? measuredHeight=null, string measuredReference=null) => Accepted && draft!=null && rules!=null &&
            draft.Confirmed && draft.Id==RequirementId && draft.Version==RequirementVersion && rules.Version==RuleVersion &&
            Fingerprint==RequirementRules.Fingerprint(draft,rules,measuredHeight,measuredReference);
    }

    public static class RequirementRules
    {
        internal static string Fingerprint(RequirementDraft d, DesignRuleSet rules, double? measuredHeight, string measuredReference)
        {
            using (var stream=new MemoryStream())
            using (var writer=new BinaryWriter(stream,Encoding.UTF8,true))
            using (var sha=SHA256.Create())
            {
                Action<string> write=s=>{ writer.Write(s!=null); if (s!=null) writer.Write(s); };
                foreach (var s in new[] {d.Id,d.Source,d.Text,d.Room,d.ObjectType,d.Location,d.HeightReference,
                    d.Purpose,d.Connection,d.Grouping,rules.Version}) write(s);
                write(d.Quantity?.ToString(CultureInfo.InvariantCulture));
                write(d.HeightMm?.ToString("R",CultureInfo.InvariantCulture));
                write(measuredHeight?.ToString("R",CultureInfo.InvariantCulture)); write(measuredReference);
                writer.Write(d.Version); writer.Write(d.Confirmed);
                var rows=(rules.Rules ?? new List<DesignRule>()).OrderBy(r=>r?.Id,StringComparer.Ordinal).ToArray();
                writer.Write(rows.Length);
                foreach (var r in rows)
                {
                    writer.Write(r!=null);
                    if (r==null) continue;
                    foreach (var s in new[] {r.Id,r.Source,r.Scope,r.ProjectId,r.Room,r.ObjectType,r.Location,r.HeightReference}) write(s);
                    write(r.HeightMm?.ToString("R",CultureInfo.InvariantCulture)); writer.Write(r.Confirmed);
                }
                writer.Flush();
                return Convert.ToBase64String(sha.ComputeHash(stream.ToArray()));
            }
        }

        public static RuleDecision Decide(RuleSuggestion suggestion, bool accept, string reviewer)
        {
            if (suggestion==null || string.IsNullOrWhiteSpace(reviewer)) throw new ArgumentException("需要审核人。");
            if (accept && suggestion.Issues.Length!=0) throw new InvalidOperationException("请先处理待确认事项。");
            return new RuleDecision { Accepted=accept, Reviewer=reviewer, RuleVersion=suggestion.RuleVersion,
                Location=suggestion.Location, HeightMm=suggestion.HeightMm, HeightReference=suggestion.HeightReference,
                Sources=(string[])suggestion.Sources.Clone(), RequirementId=suggestion.RequirementId,
                RequirementVersion=suggestion.RequirementVersion, Fingerprint=suggestion.Fingerprint };
        }

        public static RuleSuggestion Evaluate(RequirementDraft draft, DesignRuleSet rules, string projectId,
                                             double? measuredHeight=null, string measuredReference=null)
        {
            if (draft==null || rules==null || string.IsNullOrWhiteSpace(projectId)) throw new ArgumentException("需要需求、规则和项目编号。");
            var issues=new List<string>(); var sources=new List<string> {draft.Id};
            if (!draft.Confirmed) issues.Add("文字需求待确认");
            if (string.IsNullOrWhiteSpace(rules.Version)) issues.Add("规则版本待确认");
            var matching=(rules.Rules ?? new List<DesignRule>()).Where(r=>r!=null && r.Confirmed &&
                !string.IsNullOrWhiteSpace(r.Id) && !string.IsNullOrWhiteSpace(r.Source) &&
                (r.Scope=="company" || (r.Scope=="project" && r.ProjectId==projectId)) &&
                r.ObjectType==draft.ObjectType && (string.IsNullOrEmpty(r.Room) || r.Room==draft.Room)).ToArray();
            sources.AddRange(matching.Select(r=>r.Id+"@"+r.Source));
            string location=draft.Location, reference=draft.HeightReference;
            double? height=draft.HeightMm;
            if (string.IsNullOrWhiteSpace(location))
            {
                var locations=matching.Select(r=>r.Location).Where(s=>!string.IsNullOrWhiteSpace(s)).Distinct().ToArray();
                if (locations.Length==1) location=locations[0];
                else issues.Add(locations.Length>1 ? "位置规则冲突" : "位置待确认");
            }
            if (!height.HasValue)
            {
                var heights=matching.Where(r=>r.HeightMm.HasValue && r.HeightMm.Value>=0 &&
                    !double.IsInfinity(r.HeightMm.Value) && !string.IsNullOrWhiteSpace(r.HeightReference))
                    .Select(r=>Tuple.Create(r.HeightMm.Value,r.HeightReference)).Distinct().ToArray();
                if (heights.Length==1) { height=heights[0].Item1; reference=heights[0].Item2; }
                else if (heights.Length>1) issues.Add("高度规则冲突");
                else if (draft.ObjectType=="插座") issues.Add("高度待确认");
            }
            if (measuredHeight.HasValue)
            {
                if (double.IsNaN(measuredHeight.Value) || double.IsInfinity(measuredHeight.Value) || measuredHeight.Value<0 ||
                    string.IsNullOrWhiteSpace(measuredReference)) issues.Add("实测高度或基准待确认");
                else if (height.HasValue && (reference!=measuredReference || height.Value!=measuredHeight.Value))
                    issues.Add("高度与实测冲突，需核对基准和数值");
            }
            string[] drawings=draft.ObjectType=="插座" ? new[] {"强弱电点位图"} :
                draft.ObjectType=="开关" ? new[] {"强弱电点位图","开关连线图"} :
                new[] {"筒灯","射灯","吊灯","吸顶灯","灯带","灯具"}.Contains(draft.ObjectType) ?
                new[] {"天花布置图","灯具定位图","开关连线图"} : new string[0];
            if (drawings.Length==0) issues.Add("受影响图纸待确认");
            return new RuleSuggestion { Location=location, HeightMm=height, HeightReference=reference,
                Sources=sources.ToArray(), Issues=issues.ToArray(), AffectedDrawings=drawings, RuleVersion=rules.Version,
                MeasuredHeightMm=measuredHeight, MeasuredReference=measuredReference,
                RequirementId=draft.Id, RequirementVersion=draft.Version,
                Fingerprint=Fingerprint(draft,rules,measuredHeight,measuredReference) };
        }
    }
}
