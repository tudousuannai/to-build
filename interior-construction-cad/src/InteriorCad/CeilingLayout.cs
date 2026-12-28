using System;
using System.Collections.Generic;
using System.Linq;

namespace InteriorCad
{
    // The caller supplies beams intersecting this zone and confirms the survey coverage.
    public sealed class CeilingBeamLimit
    {
        public string Id { get; set; }
        public double? UndersideElevationMm { get; set; }
        public string Datum { get; set; }
        public string Source { get; set; }
        public bool Confirmed { get; set; }
    }

    public sealed class CeilingZone
    {
        public string Id { get; set; }
        public string RoomId { get; set; }
        public FloorPoint[] Boundary { get; set; }
        public string BoundarySource { get; set; }
        public bool BoundaryConfirmed { get; set; }
        public string RuleSource { get; set; }
        public bool RuleConfirmed { get; set; }
        public string Shape { get; set; }
        public double? ElevationMm { get; set; }
        public string Datum { get; set; }
        public double? RequiredBeamClearanceMm { get; set; }
        public bool BeamCoverageConfirmed { get; set; }
        public string BeamCoverageSource { get; set; }
        public CeilingBeamLimit[] Beams { get; set; }
    }

    public sealed class CeilingPlan
    {
        public string ZoneId { get; internal set; }
        public string RoomId { get; internal set; }
        public FloorPoint[] Boundary { get; internal set; }
        public string BoundarySource { get; internal set; }
        public string RuleSource { get; internal set; }
        public string BeamCoverageSource { get; internal set; }
        public string Shape { get; internal set; }
        public double? ElevationMm { get; internal set; }
        public string Datum { get; internal set; }
        public string[] Issues { get; internal set; }
        public bool Ready { get { return Issues!=null && Issues.Length==0; } }
    }

    public static class CeilingLayout
    {
        static bool Finite(double? n) { return n.HasValue && !double.IsNaN(n.Value) && !double.IsInfinity(n.Value); }
        public static CeilingPlan Plan(CeilingZone zone)
        {
            if (zone==null || string.IsNullOrWhiteSpace(zone.Id) || string.IsNullOrWhiteSpace(zone.RoomId))
                throw new ArgumentException("需要天花分区和房间编号。");
            var p=new CeilingPlan { ZoneId=zone.Id, RoomId=zone.RoomId, BoundarySource=zone.BoundarySource,
                RuleSource=zone.RuleSource, BeamCoverageSource=zone.BeamCoverageSource };
            var issues=new List<string>();
            if (!zone.BoundaryConfirmed || string.IsNullOrWhiteSpace(zone.BoundarySource) || !FloorLayout.Valid(zone.Boundary))
                issues.Add("天花边界待确认或无效");
            else p.Boundary=(FloorPoint[])zone.Boundary.Clone();
            if (!zone.RuleConfirmed || string.IsNullOrWhiteSpace(zone.RuleSource)) issues.Add("天花规则待确认");
            else
            {
                if (string.IsNullOrWhiteSpace(zone.Shape)) issues.Add("天花造型待确认");
                else p.Shape=zone.Shape;
                if (!Finite(zone.ElevationMm) || string.IsNullOrWhiteSpace(zone.Datum)) issues.Add("天花标高或基准待确认");
                else { p.ElevationMm=zone.ElevationMm; p.Datum=zone.Datum; }
            }
            if (!zone.BeamCoverageConfirmed || string.IsNullOrWhiteSpace(zone.BeamCoverageSource) || zone.Beams==null)
                issues.Add("梁底调查范围待确认");
            if (!Finite(zone.RequiredBeamClearanceMm) || zone.RequiredBeamClearanceMm<0)
                issues.Add("梁底净距要求待确认");
            foreach (var beam in zone.Beams ?? new CeilingBeamLimit[0])
            {
                if (beam==null || !beam.Confirmed || string.IsNullOrWhiteSpace(beam.Id) || string.IsNullOrWhiteSpace(beam.Source) ||
                    !Finite(beam.UndersideElevationMm) || string.IsNullOrWhiteSpace(beam.Datum) || beam.Datum!=p.Datum)
                { issues.Add("梁底标高或基准待确认："+(beam==null ? "未知" : beam.Id)); continue; }
                if (Finite(p.ElevationMm) && Finite(zone.RequiredBeamClearanceMm) &&
                    beam.UndersideElevationMm.Value-p.ElevationMm.Value<zone.RequiredBeamClearanceMm.Value)
                    issues.Add("天花与梁底净距冲突："+beam.Id);
            }
            p.Issues=issues.ToArray();
            return p;
        }
    }
}
