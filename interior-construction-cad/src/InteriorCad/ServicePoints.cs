using System;
using System.Collections.Generic;

namespace InteriorCad
{
    public enum ServiceKind { Power, LowVoltage, ColdWater, HotWater, Drain }
    public sealed class ServiceRequirement
    {
        public string Id { get; set; }
        public string RoomId { get; set; }
        public ServiceKind Kind { get; set; }
        public int? Quantity { get; set; }
        public double? HeightMm { get; set; }
        public string HeightReference { get; set; }
        public string Purpose { get; set; }
        public string Source { get; set; }
        public bool Confirmed { get; set; }
    }
    public sealed class ServicePosition
    {
        public string Id { get; set; }
        public FloorPoint Position { get; set; }
        public string Source { get; set; }
        public bool Confirmed { get; set; }
    }
    public sealed class ServicePointPlan
    {
        public string RequirementId { get; internal set; }
        public string RoomId { get; internal set; }
        public ServiceKind Kind { get; internal set; }
        public string Source { get; internal set; }
        public double? HeightMm { get; internal set; }
        public string HeightReference { get; internal set; }
        public string Purpose { get; internal set; }
        public ServicePosition[] Positions { get; internal set; }
        public string[] Issues { get; internal set; }
    }
    public static class ServicePoints
    {
        static bool Finite(double n) { return !double.IsNaN(n) && !double.IsInfinity(n); }
        public static ServicePointPlan Plan(ServiceRequirement r, ServicePosition[] positions)
        {
            if (r==null || string.IsNullOrWhiteSpace(r.Id) || string.IsNullOrWhiteSpace(r.RoomId) || !Enum.IsDefined(typeof(ServiceKind),r.Kind))
                throw new ArgumentException("需要有效的点位需求、房间和类型。");
            var p=new ServicePointPlan { RequirementId=r.Id, RoomId=r.RoomId, Kind=r.Kind, Source=r.Source,
                Positions=new ServicePosition[0] };
            var issues=new List<string>();
            if (!r.Confirmed || string.IsNullOrWhiteSpace(r.Source)) issues.Add("点位要求待确认");
            else
            {
                p.Purpose=r.Purpose;
                if (!r.HeightMm.HasValue || !Finite(r.HeightMm.Value) || string.IsNullOrWhiteSpace(r.HeightReference))
                    issues.Add("点位高度或基准待确认");
                else { p.HeightMm=r.HeightMm; p.HeightReference=r.HeightReference; }
                if ((r.Kind==ServiceKind.Power || r.Kind==ServiceKind.LowVoltage) && r.HeightReference!="完成地面")
                    issues.Add("电气点位高度须确认完成地面基准");
            }
            if (!r.Quantity.HasValue || r.Quantity.Value<0) issues.Add("点位数量待确认");
            var rows=positions ?? new ServicePosition[0];
            if (r.Quantity.HasValue && r.Quantity.Value!=rows.Length) issues.Add("点位数量与位置不一致");
            var ids=new HashSet<string>(StringComparer.Ordinal);
            var confirmed=new List<ServicePosition>();
            foreach (var row in rows)
            {
                if (row==null || string.IsNullOrWhiteSpace(row.Id) || !ids.Add(row.Id) || !row.Confirmed ||
                    string.IsNullOrWhiteSpace(row.Source) || !Finite(row.Position.X) || !Finite(row.Position.Y))
                { issues.Add("点位位置重复、无效或待确认"); continue; }
                confirmed.Add(new ServicePosition { Id=row.Id, Position=row.Position, Source=row.Source, Confirmed=true });
            }
            if (r.Confirmed && !string.IsNullOrWhiteSpace(r.Source)) p.Positions=confirmed.ToArray();
            p.Issues=issues.ToArray();
            return p;
        }
    }
}
