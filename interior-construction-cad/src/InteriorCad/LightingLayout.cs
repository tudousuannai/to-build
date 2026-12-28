using System;
using System.Collections.Generic;
using System.Linq;

namespace InteriorCad
{
    public sealed class LightLocation
    {
        public string Id { get; set; }
        public FloorPoint Position { get; set; }
        public string Source { get; set; }
        public bool Confirmed { get; set; }
        public bool Explicit { get; set; }
        public string ControlGroup { get; set; }
    }

    public sealed class LightObstacle
    {
        public string Id { get; set; }
        public FloorPoint[] Boundary { get; set; }
    }

    public sealed class LightReview
    {
        public LightLocation[] Locations { get; internal set; }
        public string[] Issues { get; internal set; }
    }

    public static class LightingLayout
    {
        static bool Contains(FloorPoint[] polygon, FloorPoint p)
        {
            bool inside=false;
            for (int i=0,j=polygon.Length-1;i<polygon.Length;j=i++)
            {
                var a=polygon[j]; var b=polygon[i];
                double cross=(b.X-a.X)*(p.Y-a.Y)-(b.Y-a.Y)*(p.X-a.X);
                if (cross==0 && p.X>=Math.Min(a.X,b.X) && p.X<=Math.Max(a.X,b.X) &&
                    p.Y>=Math.Min(a.Y,b.Y) && p.Y<=Math.Max(a.Y,b.Y)) return true;
                if ((a.Y>p.Y)!=(b.Y>p.Y) && p.X<(b.X-a.X)*(p.Y-a.Y)/(b.Y-a.Y)+a.X) inside=!inside;
            }
            return inside;
        }

        // Checks fixture centres; physical fixture envelopes require a separate clearance review.
        public static LightReview Review(CeilingPlan ceiling, LightLocation[] locations, LightObstacle[] obstacles, bool obstacleSurveyConfirmed)
        {
            var issues=new List<string>(); var accepted=new List<LightLocation>(); var ids=new HashSet<string>();
            bool ceilingReady=ceiling!=null && ceiling.Ready && FloorLayout.Valid(ceiling.Boundary);
            if (!ceilingReady) issues.Add("天花计划待确认");
            if (!obstacleSurveyConfirmed || obstacles==null) issues.Add("家具冲突调查待确认");
            var validObstacles=new List<LightObstacle>();
            foreach (var o in obstacles ?? new LightObstacle[0])
            {
                if (o==null || string.IsNullOrWhiteSpace(o.Id) || !FloorLayout.Valid(o.Boundary))
                    issues.Add("家具边界无效");
                else validObstacles.Add(o);
            }
            foreach (var l in (locations ?? new LightLocation[0]).OrderByDescending(x=>x!=null && x.Explicit))
            {
                if (l==null || string.IsNullOrWhiteSpace(l.Id) || !ids.Add(l.Id) || string.IsNullOrWhiteSpace(l.Source) ||
                    double.IsNaN(l.Position.X) || double.IsInfinity(l.Position.X) || double.IsNaN(l.Position.Y) || double.IsInfinity(l.Position.Y))
                { issues.Add("灯位编号、来源或坐标无效"); continue; }
                if (!l.Confirmed) issues.Add("灯位建议待确认："+l.Id);
                if (ceilingReady && !Contains(ceiling.Boundary,l.Position)) issues.Add("灯位超出天花："+l.Id);
                foreach (var o in validObstacles)
                    if (Contains(o.Boundary,l.Position)) issues.Add("灯位与家具冲突："+l.Id+"/"+o.Id);
                accepted.Add(new LightLocation { Id=l.Id, Position=l.Position, Source=l.Source,
                    Confirmed=l.Confirmed, Explicit=l.Explicit, ControlGroup=l.ControlGroup });
            }
            return new LightReview { Locations=accepted.ToArray(), Issues=issues.ToArray() };
        }
    }
}
