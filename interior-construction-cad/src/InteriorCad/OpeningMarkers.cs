using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;

namespace InteriorCad
{
    public partial class WallReview
    {
        // Only the transformed marker is compared with wall faces. Never edit source geometry.
        const double TransformNoise = 1e-7;

        static Span ReadMarker(Entity entity, Transaction tr, string role, string reference,
                               string label, List<WallBox> walls, out string problem)
        {
            problem = "没有唯一匹配的墙端";
            var shapes = new List<Entity>();
            var matrix = Matrix3d.Identity;
            var insert = entity as BlockReference;
            if (insert != null)
            {
                var def = (BlockTableRecord)tr.GetObject(insert.BlockTableRecord, OpenMode.ForRead);
                if (insert.IsDynamicBlock || insert is MInsertBlock || def.IsFromExternalReference ||
                    !def.Name.StartsWith(role, StringComparison.OrdinalIgnoreCase))
                {
                    problem = "复杂块或未隔离的块定义，请核对或重新导入";
                    return null;
                }
                matrix = insert.BlockTransform;
                foreach (ObjectId id in def)
                {
                    var child = (Entity)tr.GetObject(id,OpenMode.ForRead);
                    if (!child.Visible) continue;
                    if (child is BlockReference)
                    {
                        problem = "嵌套块";
                        return null;
                    }
                    if (child is Arc || child is Line) shapes.Add(child);
                }
            }
            else shapes.Add(entity);

            var options = new List<Span>();
            bool door = label.Contains("门") || label.Contains("DOOR");
            foreach (var shape in shapes)
            {
                if (shape is Line line)
                {
                    AddAxis(options, role, reference, line.StartPoint.TransformBy(matrix), line.EndPoint.TransformBy(matrix));
                }
                else if (shape is Arc arc && door)
                {
                    if (Math.Abs(arc.TotalAngle - Math.PI/2) > 1e-9)
                    {
                        problem = "非直角开门弧";
                        return null;
                    }
                    var center = arc.Center.TransformBy(matrix);
                    var a = arc.StartPoint.TransformBy(matrix);
                    var b = arc.EndPoint.TransformBy(matrix);
                    if (Math.Abs(center.DistanceTo(a)-center.DistanceTo(b)) > TransformNoise ||
                        Math.Abs((a-center).GetNormal().DotProduct((b-center).GetNormal())) > 1e-9)
                    {
                        problem = "非等比开门弧";
                        return null;
                    }
                    // Both radii are possible. Require actual jamb evidence for exactly one.
                    AddAxis(options,role,reference,center,a);
                    AddAxis(options,role,reference,center,b);
                }
            }
            if (entity is Line && options.Count==1) return options[0];
            var hits = new List<Span>();
            foreach (var s in options)
            {
                var own = walls.Where(w=>w.Role==role && s.OnAxis(w)).ToArray();
                var left = own.Where(w=>Math.Abs(s.Along(w.Bounds.MaxPoint)-s.Along(s.A))<=TransformNoise).ToArray();
                var right = own.Where(w=>Math.Abs(s.Along(w.Bounds.MinPoint)-s.Along(s.B))<=TransformNoise).ToArray();
                if (left.Length!=1 || right.Length!=1 || !s.SameBand(left[0],right[0])) continue;
                var lo = s.Along(left[0].Bounds.MaxPoint);
                var hi = s.Along(right[0].Bounds.MinPoint);
                if (hi<=lo) continue;
                bool vertical = s.Vertical;
                double offset = s.Across(s.A);
                s.A = vertical ? new Point3d(offset,lo,0) : new Point3d(lo,offset,0);
                s.B = vertical ? new Point3d(offset,hi,0) : new Point3d(hi,offset,0);
                if (!own.Any(s.Inside) && !hits.Any(h=>h.Same(s))) hits.Add(s);
            }
            if (hits.Count>1) problem="多条跨度均匹配墙端";
            return hits.Count==1 ? hits[0] : null;
        }

        static void AddAxis(List<Span> spans,string role,string reference,Point3d a,Point3d b)
        {
            if (Math.Abs(a.Z)>TransformNoise || Math.Abs(b.Z)>TransformNoise) return;
            bool vertical = Math.Abs(a.X-b.X)<=TransformNoise;
            bool horizontal = Math.Abs(a.Y-b.Y)<=TransformNoise;
            if (vertical==horizontal) return;
            if (vertical ? a.Y>b.Y : a.X>b.X) { var tmp=a; a=b; b=tmp; }
            spans.Add(new Span { Role=role,Reference=reference,A=a,
                B=vertical ? new Point3d(a.X,b.Y,0) : new Point3d(b.X,a.Y,0) });
        }
    }
}
