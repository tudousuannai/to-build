using System;
using System.Collections.Generic;
using System.Linq;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;

namespace InteriorCad
{
    public partial class WallReview
    {
        sealed class Segment
        {
            public ObjectId Id;
            public string Role, File, Layer, Handle;
            public bool Candidate, Conflict;
            public Point3d A, B;
            public double Left => Math.Min(A.X, B.X);
            public double Right => Math.Max(A.X, B.X);
        }

        // Exact XY keys: AutoCAD's geometric tolerance must not silently bridge gaps.
        static Tuple<double,double> Key(Point3d p) => Tuple.Create(p.X, p.Y);

        static int Side(Segment line, Point3d p) => Math.Sign(
            (line.B.X-line.A.X)*(p.Y-line.A.Y) - (line.B.Y-line.A.Y)*(p.X-line.A.X));

        static bool Conflict(Segment a, Segment b)
        {
            if (Math.Max(a.A.Y,a.B.Y) < Math.Min(b.A.Y,b.B.Y) ||
                Math.Max(b.A.Y,b.B.Y) < Math.Min(a.A.Y,a.B.Y)) return false;
            foreach (var p in new[] {a.A,a.B})
            {
                if (!Key(p).Equals(Key(b.A)) && !Key(p).Equals(Key(b.B))) continue;
                var u = (Key(p).Equals(Key(a.A)) ? a.B : a.A) - p;
                var v = (Key(p).Equals(Key(b.A)) ? b.B : b.A) - p;
                return u.CrossProduct(v).Z == 0 && u.DotProduct(v) > 0;
            }
            return Side(a,b.A)*Side(a,b.B) <= 0 && Side(b,a.A)*Side(b,a.B) <= 0;
        }

        static IEnumerable<Item> Trace(IEnumerable<Segment> source)
        {
            var lines = source.OrderBy(s => s.Left).ToArray();
            var incident = lines.SelectMany(s => new[] {s.A,s.B}, (s,p) => new {s,p})
                                .ToLookup(x => Key(x.p), x => x.s);
            // Reject T junctions, overlapping runs and crossings even across disconnected loops.
            for (int i=0; i<lines.Length; i++)
                for (int j=i+1; j<lines.Length && lines[j].Left<=lines[i].Right; j++)
                    if (Conflict(lines[i],lines[j])) lines[i].Conflict = lines[j].Conflict = true;

            var seen = new HashSet<Segment>();
            foreach (var seed in lines)
            {
                if (!seen.Add(seed)) continue;
                var component = new List<Segment> {seed};
                bool open = false, branch = false;
                var vertices = new HashSet<Tuple<double,double>>();
                for (int i=0; i<component.Count; i++)
                {
                    var current = component[i];
                    foreach (var p in new[] {current.A,current.B})
                    {
                        var key = Key(p);
                        if (!vertices.Add(key)) continue;
                        var neighbors = incident[key];
                        int degree = neighbors.Count();
                        open |= degree < 2;
                        branch |= degree > 2;
                        foreach (var next in neighbors)
                            if (seen.Add(next)) component.Add(next);
                    }
                }
                string error = branch ? "端点分叉" : open ? "端点未闭合" :
                    component.Count < 3 || component.Any(s => s.Conflict) ? "交叉、重叠或退化" : null;
                yield return new Item {
                    Role = seed.Role, Ids = component.Select(s => s.Id).ToArray(),
                    Usable = error == null,
                    Reason = error != null ? "待确认：" + error :
                        seed.Candidate ? "墙体候选" : "待确认：图层语义不明确",
                    Description = seed.Role + seed.Layer + " 散线 " + component.Count +
                        " 源句柄/工作句柄 " + string.Join(",",component.Select(s => s.Handle+"/"+s.Id.Handle))
                };
            }
        }
    }
}
