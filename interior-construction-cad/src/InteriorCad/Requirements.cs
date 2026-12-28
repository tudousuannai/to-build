using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Xml;

namespace InteriorCad
{
    public sealed class RequirementDraft
    {
        public string Id { get; internal set; }
        public string Source { get; internal set; }
        public string Text { get; internal set; }
        public string Room { get; set; }
        public string ObjectType { get; set; }
        public int? Quantity { get; set; }
        public string Location { get; set; }
        public double? HeightMm { get; set; }
        public string HeightReference { get; set; }
        public string Purpose { get; set; }
        public string Connection { get; set; }
        public string Grouping { get; set; }
        public int Version { get; internal set; }
        public bool Confirmed { get; internal set; }
        public string[] Issues { get; internal set; }

        internal RequirementDraft Copy() => (RequirementDraft)MemberwiseClone();
    }

    public static class RequirementParser
    {
        static readonly string[] Rooms = {"主卧","次卧","卧室","厨房","客厅","餐厅","卫生间","书房","阳台","玄关"};
        static readonly string[] Objects = {"筒灯","射灯","吊灯","吸顶灯","灯带","灯具","插座","开关"};
        static readonly string[] Locations = {"床头两侧","床头","台面上方","门边","门侧","顶面","居中","左侧","右侧"};
        static readonly Regex Height = new Regex(@"(距地|离地|台面上方|安装高度|高度)\s*(\d+(?:\.\d+)?)\s*(毫米|mm|米|m)", RegexOptions.IgnoreCase);
        static readonly Regex Link = new Regex(@"(?:由|用)([^，,；;。]+?)(?:控制|联动)");
        static readonly Regex Group = new Regex(@"(?:分|共)([一二三四五六七八九十两\d]+)组");
        static readonly Regex Uncertain = new Regex(@"可能|大概|大约|左右|待定|不确定|酌情|或者");
        const string Number = "[一二三四五六七八九十两\\d]+";

        static int? ParseNumber(string text)
        {
            int number;
            if (int.TryParse(text, NumberStyles.None, CultureInfo.InvariantCulture, out number)) return number>0 ? (int?)number : null;
            var digits = "零一二三四五六七八九";
            text=text.Replace('两','二');
            if (text.Length==1) { int n=digits.IndexOf(text[0]); return n>0 ? (int?)n : text=="十" ? (int?)10 : null; }
            if (text.Length==2 && text[0]=='十') { int n=digits.IndexOf(text[1]); return n>0 ? (int?)(10+n) : null; }
            if ((text.Length==2 || text.Length==3) && text[1]=='十')
            {
                int tens=digits.IndexOf(text[0]), ones=text.Length==3 ? digits.IndexOf(text[2]) : 0;
                if (tens>0 && ones>=0) return tens*10+ones;
            }
            return null;
        }

        internal static string[] Validate(RequirementDraft d)
        {
            var issues=new List<string>();
            if (string.IsNullOrWhiteSpace(d.Room)) issues.Add("房间待确认");
            if (string.IsNullOrWhiteSpace(d.ObjectType)) issues.Add("对象待确认");
            if (!d.Quantity.HasValue || d.Quantity.Value<=0) issues.Add("数量待确认");
            if (string.IsNullOrWhiteSpace(d.Location)) issues.Add("位置待确认");
            if (d.HeightMm.HasValue && (double.IsNaN(d.HeightMm.Value) || double.IsInfinity(d.HeightMm.Value) || d.HeightMm.Value<0))
                issues.Add("高度无效");
            if (d.HeightMm.HasValue && string.IsNullOrWhiteSpace(d.HeightReference)) issues.Add("高度基准待确认");
            if (d.ObjectType=="插座" && !d.HeightMm.HasValue) issues.Add("插座高度待确认");
            if (!string.IsNullOrWhiteSpace(d.Grouping) && string.IsNullOrWhiteSpace(d.Connection)) issues.Add("分组连接待确认");
            return issues.ToArray();
        }

        public static RequirementDraft[] Parse(string text, string source)
        {
            if (string.IsNullOrWhiteSpace(text) || string.IsNullOrWhiteSpace(source))
                throw new ArgumentException("需要文字和来源编号。");
            var clauses=Regex.Split(text,"[；;。\\r\\n]+").Select(s=>s.Trim()).Where(s=>s.Length>0).ToArray();
            var results=new List<RequirementDraft>();
            for (int i=0; i<clauses.Length; i++)
            {
                string clause=clauses[i];
                var link=Link.Match(clause);
                string main=link.Success ? clause.Remove(link.Index,link.Length) : clause;
                var rooms=Rooms.Where(main.Contains).ToArray();
                var objects=Objects.Where(main.Contains).ToArray();
                // A specific room name includes the generic bedroom name.
                if (rooms.Contains("主卧") || rooms.Contains("次卧")) rooms=rooms.Where(r=>r!="卧室").ToArray();
                if (objects.Any(o=>o!="灯具")) objects=objects.Where(o=>o!="灯具").ToArray();
                var d=new RequirementDraft { Id=source+":"+(i+1), Source=source, Text=clause, Version=1,
                    Room=rooms.Length==1 ? rooms[0] : null, ObjectType=objects.Length==1 ? objects[0] : null,
                    Connection=link.Success ? link.Value : null,
                    Grouping=Group.IsMatch(main) ? Group.Match(main).Value : null };
                if (d.ObjectType!=null)
                {
                    string obj=Regex.Escape(d.ObjectType);
                    var quantities=Regex.Matches(main, "("+Number+")\\s*(?:个|盏|套|只)\\s*"+obj)
                        .Cast<Match>().Concat(Regex.Matches(main,obj+"\\s*("+Number+")\\s*(?:个|盏|套|只)").Cast<Match>()).ToArray();
                    if (quantities.Length==1) d.Quantity=ParseNumber(quantities[0].Groups[1].Value);
                }
                var location=Locations.FirstOrDefault(main.Contains);
                d.Location=location;
                var purpose=Regex.Match(main,@"用途[:：]\s*([^，,]+)");
                if (purpose.Success) d.Purpose=purpose.Groups[1].Value.Trim();
                if (main.Contains("各")) d.Quantity=null;
                var height=Height.Match(main);
                if (height.Success && double.TryParse(height.Groups[2].Value,NumberStyles.Float,CultureInfo.InvariantCulture,out double h))
                { d.HeightMm=h*(height.Groups[3].Value.Equals("m",StringComparison.OrdinalIgnoreCase) || height.Groups[3].Value=="米" ? 1000 : 1); d.HeightReference=height.Groups[1].Value; }
                if (Uncertain.IsMatch(main))
                {
                    d.Quantity=null;
                    d.Location=null;
                    if (d.HeightMm.HasValue) d.HeightReference=null;
                }
                d.Issues=Validate(d);
                results.Add(d);
            }
            return results.ToArray();
        }
    }

    public sealed class RequirementHistory
    {
        readonly Dictionary<string,List<RequirementDraft>> versions=new Dictionary<string,List<RequirementDraft>>();
        public string[] Ids => versions.Keys.OrderBy(s=>s,StringComparer.Ordinal).ToArray();
        public void Add(RequirementDraft draft)
        {
            if (draft==null || versions.ContainsKey(draft.Id)) throw new ArgumentException("需求编号重复或无效。");
            var copy=draft.Copy(); copy.Issues=(string[])draft.Issues.Clone();
            versions.Add(copy.Id,new List<RequirementDraft> {copy});
        }
        public RequirementDraft[] Read(string id) => versions[id].Select(Clone).ToArray();
        static RequirementDraft Clone(RequirementDraft d) { var copy=d.Copy(); copy.Issues=(string[])d.Issues.Clone(); return copy; }
        public void Edit(string id, Action<RequirementDraft> edit)
        {
            var rows=versions[id]; var next=Clone(rows.Last());
            edit(next); next.Version=rows.Count+1; next.Confirmed=false; next.Issues=RequirementParser.Validate(next);
            rows.Add(Clone(next));
        }
        public void Confirm(string id)
        {
            var rows=versions[id]; var next=Clone(rows.Last());
            if (next.Issues.Length!=0) throw new InvalidOperationException("请先处理待确认项。");
            next.Version=rows.Count+1; next.Confirmed=true; rows.Add(next);
        }

        public string ToXml()
        {
            var text=new StringBuilder();
            using (var w=XmlWriter.Create(text,new XmlWriterSettings { OmitXmlDeclaration=true }))
            {
                w.WriteStartElement("requirements"); w.WriteAttributeString("format","1");
                foreach (var id in Ids) foreach (var d in versions[id])
                {
                    w.WriteStartElement("revision");
                    Action<string,string> attr=(key,value)=>{ if (value!=null) w.WriteAttributeString(key,value); };
                    attr("id",d.Id); attr("source",d.Source); attr("text",d.Text); attr("room",d.Room); attr("object",d.ObjectType);
                    attr("quantity",d.Quantity?.ToString(CultureInfo.InvariantCulture)); attr("location",d.Location);
                    attr("height",d.HeightMm?.ToString("R",CultureInfo.InvariantCulture)); attr("reference",d.HeightReference);
                    attr("purpose",d.Purpose); attr("connection",d.Connection); attr("grouping",d.Grouping);
                    attr("version",d.Version.ToString(CultureInfo.InvariantCulture)); attr("confirmed",d.Confirmed ? "1" : "0");
                    w.WriteEndElement();
                }
                w.WriteEndElement();
            }
            return text.ToString();
        }

        public static RequirementHistory FromXml(string xml)
        {
            var doc=new XmlDocument { XmlResolver=null };
            using (var reader=XmlReader.Create(new StringReader(xml),new XmlReaderSettings { DtdProcessing=DtdProcessing.Prohibit, XmlResolver=null })) doc.Load(reader);
            var root=doc.DocumentElement;
            if (root==null || root.Name!="requirements" || root.GetAttribute("format")!="1") throw new InvalidDataException("需求记录版本无效。");
            var history=new RequirementHistory();
            foreach (XmlElement e in root.SelectNodes("revision"))
            {
                Func<string,string> attr=key=>e.HasAttribute(key) ? e.GetAttribute(key) : null;
                var d=new RequirementDraft { Id=attr("id"), Source=attr("source"), Text=attr("text"), Room=attr("room"),
                    ObjectType=attr("object"), Location=attr("location"), HeightReference=attr("reference"), Purpose=attr("purpose"),
                    Connection=attr("connection"), Grouping=attr("grouping"),
                    Version=int.Parse(attr("version"),CultureInfo.InvariantCulture), Confirmed=attr("confirmed")=="1" };
                if (attr("quantity")!=null) d.Quantity=int.Parse(attr("quantity"),CultureInfo.InvariantCulture);
                if (attr("height")!=null) d.HeightMm=double.Parse(attr("height"),CultureInfo.InvariantCulture);
                if (string.IsNullOrWhiteSpace(d.Id) || string.IsNullOrWhiteSpace(d.Source) || d.Text==null) throw new InvalidDataException("需求来源无效。");
                d.Issues=RequirementParser.Validate(d);
                if (d.Confirmed && d.Issues.Length!=0) throw new InvalidDataException("确认状态与需求不符。");
                if (!history.versions.TryGetValue(d.Id,out List<RequirementDraft> rows))
                    history.versions.Add(d.Id,rows=new List<RequirementDraft>());
                if (d.Version!=rows.Count+1 || (rows.Count>0 && (rows[0].Source!=d.Source || rows[0].Text!=d.Text)))
                    throw new InvalidDataException("需求历史不连续。");
                rows.Add(d);
            }
            return history;
        }
    }
}
