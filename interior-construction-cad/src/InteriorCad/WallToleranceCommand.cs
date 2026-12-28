using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Geometry;
using Autodesk.AutoCAD.Runtime;

namespace InteriorCad
{
    public class WallToleranceCommand
    {
        static ObjectId[] Select(Editor editor, string message)
        {
            var options = new PromptSelectionOptions { MessageForAdding = message };
            var filter = new SelectionFilter(new[] { new TypedValue(0, "LWPOLYLINE") });
            var result = editor.GetSelection(options, filter);
            return result.Status == PromptStatus.OK ? result.Value.GetObjectIds() : null;
        }

        internal static bool TryBox(Polyline p, out WallBox box)
        {
            box = default(WallBox);
            if (!p.Closed || p.NumberOfVertices != 4 || p.Elevation != 0 ||
                (p.Normal-Vector3d.ZAxis).Length > 1e-12) return false;
            var points = Enumerable.Range(0,4).Select(p.GetPoint3dAt).ToArray();
            if (points.Any(v => v.Z != 0) || Enumerable.Range(0,4).Any(i => p.GetBulgeAt(i) != 0)) return false;
            double x0=points.Min(v=>v.X), x1=points.Max(v=>v.X), y0=points.Min(v=>v.Y), y1=points.Max(v=>v.Y);
            if (x0==x1 || y0==y1 || points.Select(v=>Tuple.Create(v.X,v.Y)).Distinct().Count()!=4) return false;
            for (int i=0; i<4; i++)
            {
                var a=points[i]; var b=points[(i+1)%4];
                if ((a.X!=x0 && a.X!=x1) || (a.Y!=y0 && a.Y!=y1) ||
                    ((a.X==b.X)==(a.Y==b.Y))) return false;
            }
            box = new WallBox(x0,y0,x1,y1);
            return true;
        }

        internal static WallBox[] ReadBoxes(ObjectId[][] groups, Transaction tr)
        {
            return groups.Select(group => {
                if (group.Length!=1) throw new InvalidOperationException("容差生成仅支持单个闭合矩形。");
                var id=group[0];
                var poly=tr.GetObject(id,OpenMode.ForRead) as Polyline;
                WallBox box;
                if (poly==null || poly.OwnerId!=SymbolUtilityServices.GetBlockModelSpaceId(id.Database) || !TryBox(poly,out box))
                    throw new InvalidOperationException("不支持的矩形对象 " + id.Handle);
                return box;
            }).ToArray();
        }

        [CommandMethod("ICWALLTOLGEN")]
        public void Generate()
        {
            var doc=Application.DocumentManager.MdiActiveDocument;
            var ed=doc.Editor;
            if (doc.Database.Insunits != UnitsValue.Millimeters)
            { ed.WriteMessage("\n工作图须为毫米。"); return; }
            var options=new PromptDoubleOptions("\n边界比较容差（毫米）") {
                AllowNegative=false, AllowZero=true, DefaultValue=0, UseDefaultValue=true };
            var tol=ed.GetDouble(options);
            if (tol.Status!=PromptStatus.OK) return;
            var a=Select(ed,"\n选择原始墙体矩形");
            if (a==null) return;
            var b=Select(ed,"\n选择改后墙体矩形");
            if (b==null) return;
            if (a.Intersect(b).Any()) { ed.WriteMessage("\n两组不能包含同一对象。"); return; }
            var before=a.Select(id=>new[] {id}).ToArray();
            var after=b.Select(id=>new[] {id}).ToArray();
            int[] pairs;
            try
            {
                using (var tr=doc.Database.TransactionManager.StartTransaction())
                    pairs=WallTolerance.IsolatedPairs(ReadBoxes(before,tr),ReadBoxes(after,tr),tol.Value);
            }
            catch (System.Exception ex) { ed.WriteMessage("\n无法比较："+ex.Message); return; }
            for (int i=0; i<pairs.Length; i++) if (pairs[i]>=0)
                ed.WriteMessage("\n保留候选 " + a[i].Handle + " / " + b[pairs[i]].Handle);
            ed.WriteMessage("\n按容差保留 " + pairs.Count(i=>i>=0) + " 对；其他对象按精确区域差集处理。保留采用原始边界。");
            var confirm=new PromptKeywordOptions("\n确认以上处理并生成模型空间结果？ [Yes/No]", "Yes No");
            confirm.AllowNone=false;
            if (ed.GetKeywords(confirm).StringResult!="Yes") return;
            WallCommands.GenerateConfirmed(before,after,false,null,tol.Value,pairs);
        }

        [CommandMethod("ICWALLTOLREVIEW")]
        public void Review()
        {
            var doc = Application.DocumentManager.MdiActiveDocument;
            var ed = doc.Editor;
            if (doc.Database.Insunits != UnitsValue.Millimeters)
            { ed.WriteMessage("\n工作图须为毫米。"); return; }
            var options = new PromptDoubleOptions("\n边界比较容差（毫米）") {
                AllowNegative=false, AllowZero=true, DefaultValue=0, UseDefaultValue=true };
            var tolerance = ed.GetDouble(options);
            if (tolerance.Status != PromptStatus.OK) return;
            var before=Select(ed,"\n选择原始墙体矩形");
            if (before==null) return;
            var after=Select(ed,"\n选择改后墙体矩形");
            if (after==null) return;
            if (before.Intersect(after).Any()) { ed.WriteMessage("\n两组不能包含同一对象。"); return; }
            using (var tr=doc.Database.TransactionManager.StartTransaction())
            {
                var a=new List<WallBox>(); var b=new List<WallBox>();
                var ai=new List<ObjectId>(); var bi=new List<ObjectId>();
                var modelId=SymbolUtilityServices.GetBlockModelSpaceId(doc.Database);
                foreach (var pair in new[] { Tuple.Create(before,a,ai), Tuple.Create(after,b,bi) })
                    foreach (var id in pair.Item1)
                    {
                        var poly=tr.GetObject(id,OpenMode.ForRead) as Polyline;
                        WallBox box;
                        if (poly==null || poly.OwnerId!=modelId || !TryBox(poly,out box))
                        { ed.WriteMessage("\n待确认，暂不比较对象 " + id.Handle); continue; }
                        pair.Item2.Add(box); pair.Item3.Add(id);
                    }
                var matches=WallTolerance.Candidates(a.ToArray(),b.ToArray(),tolerance.Value);
                var reverse=new int[b.Count];
                foreach (var list in matches) foreach (var j in list) reverse[j]++;
                for (int i=0; i<a.Count; i++)
                {
                    var candidates=matches[i];
                    string state=candidates.Length==0 ? "无匹配，需核查变化" :
                        candidates.Length==1 && reverse[candidates[0]]==1 ? "唯一候选" : "匹配有歧义";
                    ed.WriteMessage("\n原始 " + ai[i].Handle + "：" + state + "；改后 " +
                        string.Join(",",candidates.Select(j=>bi[j].Handle.ToString())));
                }
                for (int j=0; j<b.Count; j++) if (reverse[j]==0)
                    ed.WriteMessage("\n改后 " + bi[j].Handle + "：无匹配，需核查变化");
                ed.WriteMessage("\n仅比较轴向矩形边界。请核对候选；未修改图元或生成拆改结果。");
            }
        }
    }
}
