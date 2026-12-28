using System;
using System.Collections.Generic;
using System.Linq;

namespace InteriorCad
{
    public struct FloorPoint
    {
        public double X, Y;
        public FloorPoint(double x, double y) { X=x; Y=y; }
    }

    public sealed class FloorZone
    {
        public string Id { get; set; }
        public string RoomId { get; set; }
        public string BoundarySource { get; set; }
        public bool BoundaryConfirmed { get; set; }
        public FloorPoint[] Boundary { get; set; }
        public string MaterialCode { get; set; }
        public string RuleSource { get; set; }
        public bool RuleConfirmed { get; set; }
        public double? DirectionDegrees { get; set; }
        public FloorPoint? DirectionOrigin { get; set; }
    }

    public sealed class FloorLayoutPlan
    {
        public string ZoneId { get; internal set; }
        public string RoomId { get; internal set; }
        public string BoundarySource { get; internal set; }
        public string RuleSource { get; internal set; }
        public FloorPoint[] Boundary { get; internal set; }
        public string MaterialCode { get; internal set; }
        public FloorPoint? LabelPoint { get; internal set; }
        public double? DirectionDegrees { get; internal set; }
        public FloorPoint? DirectionOrigin { get; internal set; }
        public string[] Issues { get; internal set; }
    }

    public static class FloorLayout
    {
        static bool Finite(double x) { return !double.IsNaN(x) && !double.IsInfinity(x); }
        static double Cross(FloorPoint a, FloorPoint b, FloorPoint c)
        { return (b.X-a.X)*(c.Y-a.Y)-(b.Y-a.Y)*(c.X-a.X); }
        static bool On(FloorPoint a, FloorPoint b, FloorPoint p)
        { return Cross(a,b,p)==0 && p.X>=Math.Min(a.X,b.X) && p.X<=Math.Max(a.X,b.X) && p.Y>=Math.Min(a.Y,b.Y) && p.Y<=Math.Max(a.Y,b.Y); }
        static bool Intersects(FloorPoint a, FloorPoint b, FloorPoint c, FloorPoint d)
        {
            double x=Cross(a,b,c), y=Cross(a,b,d), z=Cross(c,d,a), w=Cross(c,d,b);
            return ((x>0 && y<0 || x<0 && y>0) && (z>0 && w<0 || z<0 && w>0)) ||
                On(a,b,c) || On(a,b,d) || On(c,d,a) || On(c,d,b);
        }
        internal static bool Valid(FloorPoint[] p)
        {
            if (p==null || p.Length<3 || p.Any(v=>!Finite(v.X) || !Finite(v.Y))) return false;
            double area=0;
            for (int i=0;i<p.Length;i++)
            {
                var a=p[i]; var b=p[(i+1)%p.Length];
                if (a.X==b.X && a.Y==b.Y) return false;
                area+=a.X*b.Y-b.X*a.Y;
                for (int j=i+1;j<p.Length;j++)
                {
                    if (j==i+1 || i==0 && j==p.Length-1) continue;
                    if (Intersects(a,b,p[j],p[(j+1)%p.Length])) return false;
                }
            }
            return Finite(area) && area!=0;
        }
        // Choose an interior point on a scanline between distinct vertex heights.
        static FloorPoint Interior(FloorPoint[] p)
        {
            var ys=p.Select(v=>v.Y).Distinct().OrderBy(v=>v).ToArray();
            double best=-1; var point=p[0];
            for (int k=1;k<ys.Length;k++)
            {
                double y=ys[k-1]+(ys[k]-ys[k-1])/2;
                var xs=new List<double>();
                for (int i=0;i<p.Length;i++)
                {
                    var a=p[i]; var b=p[(i+1)%p.Length];
                    if ((a.Y>y)!=(b.Y>y)) xs.Add(a.X+(y-a.Y)*(b.X-a.X)/(b.Y-a.Y));
                }
                xs.Sort();
                for (int i=1;i<xs.Count;i+=2)
                    if (xs[i]-xs[i-1]>best) { best=xs[i]-xs[i-1]; point=new FloorPoint(xs[i-1]+best/2,y); }
            }
            return point;
        }
        public static FloorLayoutPlan Plan(FloorZone zone)
        {
            if (zone==null || string.IsNullOrWhiteSpace(zone.Id) || string.IsNullOrWhiteSpace(zone.RoomId))
                throw new ArgumentException("需要分区和房间编号。");
            var issues=new List<string>();
            var plan=new FloorLayoutPlan { ZoneId=zone.Id, RoomId=zone.RoomId,
                BoundarySource=zone.BoundarySource, RuleSource=zone.RuleSource };
            if (!zone.BoundaryConfirmed || string.IsNullOrWhiteSpace(zone.BoundarySource) || !Valid(zone.Boundary))
                issues.Add("房间边界缺失、无效或待确认");
            else { plan.Boundary=(FloorPoint[])zone.Boundary.Clone(); plan.LabelPoint=Interior(plan.Boundary); }
            if (!zone.RuleConfirmed || string.IsNullOrWhiteSpace(zone.RuleSource)) issues.Add("铺装规则待确认");
            else
            {
                if (string.IsNullOrWhiteSpace(zone.MaterialCode)) issues.Add("材料编号待确认");
                else plan.MaterialCode=zone.MaterialCode;
                if (!zone.DirectionDegrees.HasValue || !Finite(zone.DirectionDegrees.Value)) issues.Add("铺装方向待确认");
                else if (!zone.DirectionOrigin.HasValue || !Finite(zone.DirectionOrigin.Value.X) || !Finite(zone.DirectionOrigin.Value.Y))
                    issues.Add("铺装定位点待确认");
                else { plan.DirectionDegrees=((zone.DirectionDegrees.Value%360)+360)%360; plan.DirectionOrigin=zone.DirectionOrigin; }
            }
            plan.Issues=issues.ToArray();
            return plan;
        }
    }
}
