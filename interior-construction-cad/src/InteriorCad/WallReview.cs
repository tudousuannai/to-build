using System;
using System.Linq;
using System.Collections.Generic;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Runtime;

namespace InteriorCad
{
    public partial class WallReview
    {
        class Item
        {
            public ObjectId[] Ids;
            public string Role, Description, Reason;
            public bool Usable;
        }

        static string[] Source(Entity e, Transaction tr)
        {
            if (e.ExtensionDictionary.IsNull) return null;
            var dict = (DBDictionary)tr.GetObject(e.ExtensionDictionary, OpenMode.ForRead);
            if (!dict.Contains("IC_SOURCE_V1")) return null;
            var rec = (Xrecord)tr.GetObject(dict.GetAt("IC_SOURCE_V1"), OpenMode.ForRead);
            string[] f;
            using (var data = rec.Data)
                f = data?.AsArray().Select(x => x.Value as string ?? "").ToArray();
            if (f == null || f.Length != 8 || f[0] != "v1" ||
                (f[1] != "IC-IN-原始-" && f[1] != "IC-IN-改后-"))
                throw new InvalidOperationException("来源记录异常，工作图句柄 " + e.Handle);
            return f;
        }

        static IEnumerable<Item> Scan(Database db, Transaction tr)
        {
            var lines = new List<Segment>();
            var model = (BlockTableRecord)tr.GetObject(SymbolUtilityServices.GetBlockModelSpaceId(db), OpenMode.ForRead);
            foreach (ObjectId id in model)
            {
                var e = (Entity)tr.GetObject(id, OpenMode.ForRead);
                var f = Source(e,tr);
                if (f == null) continue;
                string label = (f[4] + " " + f[5]).ToUpperInvariant();
                var poly = e as Polyline;
                bool usable = poly != null && poly.Closed && poly.NumberOfVertices >= 3 &&
                    Math.Abs(poly.Elevation) <= 1e-6 && (poly.Normal - Vector3d.ZAxis).Length <= 1e-6 &&
                    Math.Abs(poly.Area) > 0;
                bool furniture = new[] { "家具", "柜", "FURN", "CABINET", "SOFA" }.Any(label.Contains);
                bool wall = f[4].Contains("墙体") || f[4].ToUpperInvariant().Split('-', '_', ' ').Contains("WALL");
                bool ambiguous = new[] { "拆除", "标注", "填充", "门窗", "DIM", "HATCH" }.Any(label.Contains);
                if (e is Line line && !furniture && line.StartPoint.Z == 0 && line.EndPoint.Z == 0)
                {
                    lines.Add(new Segment { Id=id, Role=f[1], File=f[2], Handle=f[3], Layer=f[4],
                        Candidate=wall && !ambiguous, A=line.StartPoint, B=line.EndPoint });
                    continue;
                }
                string reason = furniture ? "排除" : !usable ? "待确认：缺少有效 XY 闭合多段线" :
                    wall && !ambiguous ? "墙体候选" : "待确认：图层语义不明确";
                yield return new Item { Ids=new[] { id }, Role=f[1], Usable=usable, Reason=reason,
                    Description=$"{f[1]}{f[4]} {f[5]} 源句柄 {f[3]} 工作句柄 {id.Handle}" };
            }
            foreach (var bucket in lines.GroupBy(l => new { l.Role, l.File, l.Layer }))
                foreach (var item in Trace(bucket)) yield return item;
        }

        [CommandMethod("ICWALLREVIEW")]
        public void Review() { Run(false); }

        [CommandMethod("ICWALLCONFIRM")]
        public void Confirm() { Run(true); }

        [CommandMethod("ICWALLMODEL")]
        public void ModelOnly() { Run(true, false); }

        static void Run(bool confirm, bool layouts = true, bool reuse = false)
        {
            var doc = Application.DocumentManager.MdiActiveDocument;
            var ed = doc.Editor;
            var db = doc.Database;
            try
            {
                Item[] items;
                var chosen = new HashSet<ObjectId>();
                using (var tr = db.TransactionManager.StartTransaction())
                {
                    items = Scan(db, tr).ToArray();
                    if (reuse) chosen = LoadReview(db,tr,items);
                }
                foreach (var item in items)
                    ed.WriteMessage("\n" + item.Reason + " " + item.Description);
                int candidates = items.Count(i => i.Reason == "墙体候选");
                int excluded = items.Count(i => i.Reason == "排除");
                ed.WriteMessage($"\n墙体候选 {candidates}，排除 {excluded}，待确认 {items.Length-candidates-excluded}");
                if (!confirm) return;
                var before = new List<ObjectId[]>();
                var after = new List<ObjectId[]>();
                foreach (var item in items.Where(i => i.Usable))
                {
                    if (reuse)
                    {
                        if (chosen.Contains(item.Ids[0]))
                            (item.Role == "IC-IN-原始-" ? before : after).Add(item.Ids);
                        continue;
                    }
                    var prompt = new PromptKeywordOptions("\n" + item.Description + " " + item.Reason +
                        " 纳入墙体？ [Yes/No]", "Yes No") { AllowNone = false };
                    var answer = ed.GetKeywords(prompt);
                    if (answer.Status != PromptStatus.OK) return;
                    if (answer.StringResult == "Yes")
                    {
                        chosen.Add(item.Ids[0]);
                        (item.Role == "IC-IN-原始-" ? before : after).Add(item.Ids);
                    }
                }
                if (before.Count == 0 || after.Count == 0)
                {
                    ed.WriteMessage("\n两组均需确认有效墙体，已取消生成。");
                    return;
                }
                if (reuse)
                    ed.WriteMessage($"\n复用审核：原始 {before.Count}，改后 {after.Count}，跳过 {items.Count(i=>i.Usable)-chosen.Count}");
                var final = ed.GetKeywords(new PromptKeywordOptions(
                    $"\n原始 {before.Count}，改后 {after.Count}。未闭合对象及块不参与。生成拆改图？ [Yes/No]", "Yes No"));
                if (final.Status == PromptStatus.OK && final.StringResult == "Yes")
                    WallCommands.GenerateConfirmed(before.ToArray(), after.ToArray(), layouts,
                        tr => SaveReview(db,tr,items,chosen));
            }
            catch (System.Exception ex) { ed.WriteMessage("\n墙体审核失败：" + ex.Message); }
        }
    }
}
