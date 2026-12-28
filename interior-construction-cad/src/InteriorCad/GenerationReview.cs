using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Xml;

namespace InteriorCad
{
    // A stable ID is assigned by the generating module. Fingerprints describe its geometry and properties.
    public sealed class ManagedStamp
    {
        public string Id { get; }
        public string Sheet { get; }
        public string Fingerprint { get; }
        public ManagedStamp(string id, string sheet, string fingerprint)
        {
            if (string.IsNullOrWhiteSpace(id) || string.IsNullOrWhiteSpace(sheet) || string.IsNullOrWhiteSpace(fingerprint))
                throw new ArgumentException("需要对象编号、图纸编号和指纹。");
            Id=id; Sheet=sheet; Fingerprint=fingerprint;
        }
    }

    public sealed class GenerationChange
    {
        public string Id { get; internal set; }
        public ManagedStamp Baseline { get; internal set; }
        public ManagedStamp Current { get; internal set; }
        public ManagedStamp Proposed { get; internal set; }
        public string Action { get; internal set; }
        public string Reason { get; internal set; }
    }

    public sealed class GenerationChoice
    {
        public string Reviewer { get; internal set; }
        public string Choice { get; internal set; }
        internal GenerationChange Change { get; set; }
    }

    public static class GenerationReview
    {
        static bool Same(ManagedStamp a, ManagedStamp b) => a==null || b==null ? a==b :
            a.Id==b.Id && a.Sheet==b.Sheet && a.Fingerprint==b.Fingerprint;

        static Dictionary<string,ManagedStamp> Index(IEnumerable<ManagedStamp> stamps)
        {
            var result=new Dictionary<string,ManagedStamp>(StringComparer.Ordinal);
            foreach (var stamp in stamps)
            {
                if (stamp==null || result.ContainsKey(stamp.Id)) throw new ArgumentException("对象编号重复或无效。");
                result.Add(stamp.Id,stamp);
            }
            return result;
        }

        public static GenerationChange[] Plan(ManagedStamp[] baseline, ManagedStamp[] current, ManagedStamp[] proposed)
        {
            var a=Index(baseline); var b=Index(current); var c=Index(proposed);
            var result=new List<GenerationChange>();
            foreach (var id in a.Keys.Union(b.Keys).Union(c.Keys).OrderBy(s=>s,StringComparer.Ordinal))
            {
                a.TryGetValue(id,out ManagedStamp old); b.TryGetValue(id,out ManagedStamp now);
                c.TryGetValue(id,out ManagedStamp next);
                string action, reason;
                if (old==null)
                {
                    if (now==null) { action="create"; reason="新对象"; }
                    else { action="conflict"; reason="现有对象没有生成基线"; }
                }
                else if (Same(old,next)) { action="keep"; reason=Same(old,now) ? "无变化" : "保留人工修改或删除"; }
                else if (Same(now,next)) { action="keep"; reason="当前内容已与新要求一致"; }
                else if (!Same(old,now)) { action="conflict"; reason="人工修改与新要求同时变化"; }
                else if (next==null) { action="remove"; reason="新要求移除对象"; }
                else { action="replace"; reason="生成内容变化"; }
                result.Add(new GenerationChange { Id=id, Baseline=old, Current=now, Proposed=next, Action=action, Reason=reason });
            }
            return result.ToArray();
        }

        public static GenerationChoice Decide(GenerationChange change, string choice, string reviewer)
        {
            if (change==null || change.Action!="conflict" || (choice!="keep" && choice!="replace") ||
                string.IsNullOrWhiteSpace(reviewer)) throw new ArgumentException("冲突需由审核人选择保留或覆盖。");
            return new GenerationChoice { Change=change, Choice=choice, Reviewer=reviewer };
        }

        public static bool IsCurrent(GenerationChoice choice, GenerationChange change) => choice!=null && change!=null &&
            change.Action=="conflict" && choice.Change.Id==change.Id && Same(choice.Change.Baseline,change.Baseline) &&
            Same(choice.Change.Current,change.Current) && Same(choice.Change.Proposed,change.Proposed);
    }

    public sealed class GenerationAudit
    {
        public string Version { get; internal set; }
        public string Parent { get; internal set; }
        public string InputVersion { get; internal set; }
        public string RuleVersion { get; internal set; }
        public GenerationChange[] Changes { get; internal set; }
        public GenerationChoice[] Choices { get; internal set; }

        static void Stamp(XmlWriter w, string name, ManagedStamp stamp)
        {
            if (stamp==null) return;
            w.WriteStartElement(name); w.WriteAttributeString("id",stamp.Id);
            w.WriteAttributeString("sheet",stamp.Sheet); w.WriteAttributeString("fingerprint",stamp.Fingerprint); w.WriteEndElement();
        }

        public static void SaveNew(string path, string version, string parent, string inputVersion, string ruleVersion,
                                   GenerationChange[] changes, GenerationChoice[] choices)
        {
            if (string.IsNullOrWhiteSpace(version) || string.IsNullOrWhiteSpace(inputVersion) || string.IsNullOrWhiteSpace(ruleVersion))
                throw new ArgumentException("需要版本、输入和规则编号。");
            var decisions=choices.ToDictionary(c=>c.Change.Id,StringComparer.Ordinal);
            foreach (var pair in decisions)
                if (!changes.Any(c=>c.Id==pair.Key && GenerationReview.IsCurrent(pair.Value,c)))
                    throw new ArgumentException("审核决定已失效。");
            string temp=Path.Combine(Path.GetDirectoryName(Path.GetFullPath(path)),Guid.NewGuid().ToString("N")+".tmp");
            try
            {
                using (var stream=new FileStream(temp,FileMode.CreateNew,FileAccess.Write,FileShare.None))
                using (var w=XmlWriter.Create(stream,new XmlWriterSettings { Indent=true }))
                {
                    w.WriteStartElement("generation"); w.WriteAttributeString("version",version);
                    w.WriteAttributeString("parent",parent ?? ""); w.WriteAttributeString("input",inputVersion);
                    w.WriteAttributeString("rules",ruleVersion);
                    foreach (var c in changes)
                    {
                        w.WriteStartElement("change"); w.WriteAttributeString("id",c.Id); w.WriteAttributeString("action",c.Action);
                        w.WriteAttributeString("reason",c.Reason);
                        if (decisions.TryGetValue(c.Id,out GenerationChoice choice))
                        { w.WriteAttributeString("choice",choice.Choice); w.WriteAttributeString("reviewer",choice.Reviewer); }
                        Stamp(w,"baseline",c.Baseline); Stamp(w,"current",c.Current); Stamp(w,"proposed",c.Proposed);
                        w.WriteEndElement();
                    }
                    w.WriteEndElement();
                }
                File.Move(temp,path);
            }
            finally { if (File.Exists(temp)) File.Delete(temp); }
        }

        static ManagedStamp ReadStamp(XmlElement parent, string name)
        {
            var item=parent[name];
            return item==null ? null : new ManagedStamp(item.GetAttribute("id"),item.GetAttribute("sheet"),item.GetAttribute("fingerprint"));
        }

        public static GenerationAudit Load(string path)
        {
            var doc=new XmlDocument { XmlResolver=null };
            using (var reader=XmlReader.Create(path,new XmlReaderSettings { DtdProcessing=DtdProcessing.Prohibit, XmlResolver=null })) doc.Load(reader);
            var root=doc.DocumentElement;
            if (root==null || root.Name!="generation") throw new InvalidDataException("无效生成记录。");
            var changes=new List<GenerationChange>(); var choices=new List<GenerationChoice>(); var ids=new HashSet<string>();
            foreach (XmlElement e in root.SelectNodes("change"))
            {
                var c=new GenerationChange { Id=e.GetAttribute("id"), Action=e.GetAttribute("action"), Reason=e.GetAttribute("reason"),
                    Baseline=ReadStamp(e,"baseline"), Current=ReadStamp(e,"current"), Proposed=ReadStamp(e,"proposed") };
                if (string.IsNullOrWhiteSpace(c.Id) || !ids.Add(c.Id) ||
                    new[] {c.Baseline,c.Current,c.Proposed}.Any(s=>s!=null && s.Id!=c.Id) ||
                    !new[] {"keep","create","remove","replace","conflict"}.Contains(c.Action))
                    throw new InvalidDataException("无效对象记录。");
                changes.Add(c);
                if (e.HasAttribute("choice")) choices.Add(GenerationReview.Decide(c,e.GetAttribute("choice"),e.GetAttribute("reviewer")));
            }
            return new GenerationAudit { Version=root.GetAttribute("version"), Parent=root.GetAttribute("parent"),
                InputVersion=root.GetAttribute("input"), RuleVersion=root.GetAttribute("rules"),
                Changes=changes.ToArray(), Choices=choices.ToArray() };
        }
    }
}
