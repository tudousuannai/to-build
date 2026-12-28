using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using Autodesk.AutoCAD.Runtime;

namespace InteriorCad
{
    public partial class WallReview
    {
        sealed class WallBox
        {
            public string Role, Reference;
            public Extents3d Bounds;
        }

        sealed class Span
        {
            public string Role, Reference;
            public Point3d A,B;
            public bool Vertical => A.X == B.X;
            public double Along(Point3d p) => Vertical ? p.Y : p.X;
            public double Across(Point3d p) => Vertical ? p.X : p.Y;
            public bool Same(Span other) => Key(A).Equals(Key(other.A)) && Key(B).Equals(Key(other.B));
            public string Position => FormattableString.Invariant($"({A.X},{A.Y})-({B.X},{B.Y})");

            public bool OnAxis(WallBox w) =>
                Across(w.Bounds.MinPoint) < Across(A) && Across(A) < Across(w.Bounds.MaxPoint);
            public bool Inside(WallBox w) => OnAxis(w) &&
                Along(w.Bounds.MinPoint) < Along(B) && Along(w.Bounds.MaxPoint) > Along(A);
            public bool SameBand(WallBox x, WallBox y) =>
                Across(x.Bounds.MinPoint)==Across(y.Bounds.MinPoint) &&
                Across(x.Bounds.MaxPoint)==Across(y.Bounds.MaxPoint);
        }

        static bool IsBox(Item item, Transaction tr, out Extents3d bounds)
        {
            bounds = new Extents3d();
            var pts = new List<Point3d>();
            foreach (var id in item.Ids)
            {
                var obj = tr.GetObject(id,OpenMode.ForRead);
                if (obj is Polyline poly)
                {
                    if (poly.NumberOfVertices!=4 || poly.Elevation!=0) return false;
                    for (int i=0;i<4;i++)
                    {
                        if (poly.GetBulgeAt(i)!=0) return false;
                        pts.Add(poly.GetPoint3dAt(i));
                        pts.Add(poly.GetPoint3dAt((i+1)%4));
                    }
                }
                else if (obj is Line line) { pts.Add(line.StartPoint); pts.Add(line.EndPoint); }
            }
            if (pts.Count!=8 || pts.Select(p=>p.X).Distinct().Count()!=2 ||
                pts.Select(p=>p.Y).Distinct().Count()!=2 || pts.Select(Key).Distinct().Count()!=4) return false;
            for (int i=0;i<8;i+=2)
                if ((pts[i].X==pts[i+1].X)==(pts[i].Y==pts[i+1].Y)) return false;
            bounds = new Extents3d(pts[0],pts[0]);
            foreach (var p in pts) bounds.AddPoint(p);
            return true;
        }

        [CommandMethod("ICOPENINGS")]
        public void Openings()
        {
            var doc = Application.DocumentManager.MdiActiveDocument;
            var ed = doc.Editor;
            var db = doc.Database;
            if (db.Insunits!=UnitsValue.Millimeters || !db.TileMode)
            {
                ed.WriteMessage("\n请在毫米工作图的模型空间运行。");
                return;
            }
            try
            {
                var walls = new List<WallBox>();
                var spans = new List<Span>();
                int pending=0, kept=0, added=0, removed=0;
                using (var tr=db.TransactionManager.StartTransaction())
                {
                    foreach (var item in Scan(db,tr))
                    {
                        if (item.Reason!="墙体候选") continue;
                        if (IsBox(item,tr,out var box))
                            walls.Add(new WallBox { Role=item.Role, Bounds=box, Reference=item.Description });
                        else
                        {
                            pending++;
                            ed.WriteMessage("\n待确认 非矩形墙未参与洞口计算 " + item.Description);
                        }
                    }
                    var model=(BlockTableRecord)tr.GetObject(SymbolUtilityServices.GetBlockModelSpaceId(db),OpenMode.ForRead);
                    foreach (ObjectId id in model)
                    {
                        var e=(Entity)tr.GetObject(id,OpenMode.ForRead);
                        var f=Source(e,tr);
                        if (f==null) continue;
                        var label=(f[4]+" "+f[5]).ToUpperInvariant();
                        if (!new[]{"门","窗","DOOR","WINDOW","OPENING"}.Any(label.Contains) ||
                            new[]{"窗帘","门套","柜门","标注","CURTAIN"}.Any(label.Contains)) continue;
                        string reference=$"{f[1]}{f[4]} {f[5]} 源句柄 {f[3]} 工作句柄 {id.Handle}";
                        var s=ReadMarker(e,tr,f[1],reference,label,walls,out var problem);
                        if (s==null)
                        {
                            pending++;
                            ed.WriteMessage("\n待确认 "+problem+" "+reference);
                            continue;
                        }
                        spans.Add(s);
                    }
                }

                ed.Regen();
                foreach (var s in spans)
                {
                    var own=walls.Where(w=>w.Role==s.Role && s.OnAxis(w)).ToArray();
                    var left=own.Where(w=>s.Along(w.Bounds.MaxPoint)==s.Along(s.A)).ToArray();
                    var right=own.Where(w=>s.Along(w.Bounds.MinPoint)==s.Along(s.B)).ToArray();
                    var other=walls.Where(w=>w.Role!=s.Role && s.OnAxis(w)).ToArray();
                    var matches=spans.Where(t=>t.Role!=s.Role && s.Same(t)).ToArray();
                    string reason=null, state="待确认", refs=s.Reference;
                    int color=2;
                    if (left.Length!=1 || right.Length!=1 || !s.SameBand(left[0],right[0]) || own.Any(s.Inside))
                        reason="墙端与跨度不匹配";
                    else if (spans.Count(t=>s.Role==t.Role && s.Same(t))!=1 || matches.Length>1)
                        reason="重复跨度";
                    else
                    {
                        refs+=" 墙引用 "+left[0].Reference+" / "+right[0].Reference;
                        if (matches.Length==1)
                        {
                            var ends=other.Where(w=>s.Along(w.Bounds.MaxPoint)==s.Along(s.A) ||
                                s.Along(w.Bounds.MinPoint)==s.Along(s.B)).ToArray();
                            if (ends.Length!=2 || !ends.All(w=>s.SameBand(left[0],w)) || other.Any(s.Inside) ||
                                !ends.Any(w=>s.Along(w.Bounds.MaxPoint)==s.Along(s.A)) ||
                                !ends.Any(w=>s.Along(w.Bounds.MinPoint)==s.Along(s.B)))
                                reason="对侧墙端不一致";
                            else
                            {
                                if (s.Role=="IC-IN-改后-") continue;
                                state="保留"; kept++; color=3;
                                refs+=" 对侧 "+matches[0].Reference+" "+string.Join(" / ",ends.Select(w=>w.Reference));
                            }
                        }
                        else
                        {
                            var cover=other.Where(s.Inside).ToArray();
                            if (cover.Length!=1 || !s.SameBand(left[0],cover[0]) ||
                                s.Along(cover[0].Bounds.MinPoint)>s.Along(s.A) ||
                                s.Along(cover[0].Bounds.MaxPoint)<s.Along(s.B))
                                reason="对侧缺少连续实墙证据";
                            else
                            {
                                refs+=" 对侧 "+cover[0].Reference;
                                if (s.Role=="IC-IN-改后-") { state="新增"; added++; color=1; }
                                else { state="取消"; removed++; color=6; }
                            }
                        }
                    }
                    if (reason!=null) pending++;
                    ed.WriteMessage("\n"+state+" "+s.Position+" "+reason+" "+refs);
                    ed.DrawVector(s.A,s.B,color,false);
                }
                ed.WriteMessage($"\n洞口预览：保留 {kept}，新增 {added}，取消 {removed}，待确认 {pending}。仅供复核，结构变化须专业确认。");
            }
            catch (System.Exception ex) { ed.WriteMessage("\n洞口预览失败："+ex.Message); }
        }
    }
}
