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
    public partial class WallCommands
    {
        const string App = "INTERIOR_CAD";
        const string Original = "IC-原始墙体";
        const string After = "IC-改后墙体";
        const string Retained = "IC-保留墙体";
        const string Removed = "IC-拆除墙体";
        const string Added = "IC-新建墙体";
        static readonly string[] LayoutNames = { "IC-原始墙体图", "IC-拆除图", "IC-新建墙体图" };

        [CommandMethod("ICWALLS")]
        public void GenerateWalls()
        {
            var doc = Application.DocumentManager.MdiActiveDocument;
            var ed = doc.Editor;
            var db = doc.Database;
            if (db.Insunits != UnitsValue.Millimeters)
            {
                ed.WriteMessage("\n请先将图形单位设置为毫米，并确认实际尺寸。");
                return;
            }
            var before = SelectWalls(ed, "\n选择原始墙体闭合多段线");
            if (before == null) return;
            var after = SelectWalls(ed, "\n选择改后墙体闭合多段线");
            if (after == null) return;
            GenerateConfirmed(before.Select(id => new[] { id }).ToArray(), after.Select(id => new[] { id }).ToArray());
        }

        internal static void GenerateConfirmed(ObjectId[][] before, ObjectId[][] after, bool layouts = true,
            Action<Transaction> recordReview = null, double tolerance = 0, int[] tolerancePairs = null)
        {
            var doc = Application.DocumentManager.MdiActiveDocument;
            var ed = doc.Editor;
            var db = doc.Database;
            if (db.Insunits != UnitsValue.Millimeters)
            {
                ed.WriteMessage("\n工作图须为毫米。");
                return;
            }
            if (before.SelectMany(g => g).Intersect(after.SelectMany(g => g)).Any())
            {
                ed.WriteMessage("\n两组选取不能包含同一个对象。");
                return;
            }
            try
            {
                Extents3d ext;
                using (var tr = db.TransactionManager.StartTransaction())
                {
                    var originals = ReadRegions(before, tr);
                    var owned = new List<DBObject>();
                    owned.AddRange(originals);
                    try
                    {
                        var changed = ReadRegions(after, tr);
                        owned.AddRange(changed);
                        var remainingOriginals = originals;
                        var remainingChanged = changed;
                        if (tolerancePairs != null)
                        {
                            if (originals.Count!=before.Length || changed.Count!=after.Length)
                                throw new InvalidOperationException("矩形区域数量不一致。");
                            var a = WallToleranceCommand.ReadBoxes(before,tr);
                            var b = WallToleranceCommand.ReadBoxes(after,tr);
                            var current = WallTolerance.IsolatedPairs(a,b,tolerance);
                            if (!current.SequenceEqual(tolerancePairs))
                                throw new InvalidOperationException("容差候选已变化，请重新核对。");
                            var paired = new HashSet<int>(current.Where(i => i>=0));
                            remainingOriginals = originals.Where((r,i) => current[i]<0).ToList();
                            remainingChanged = changed.Where((r,i) => !paired.Contains(i)).ToList();
                        }
                        var demolished = Difference(remainingOriginals, remainingChanged);
                        owned.AddRange(demolished);
                        var constructed = Difference(remainingChanged, remainingOriginals);
                        owned.AddRange(constructed);
                        var retained = Difference(remainingOriginals, demolished);
                        owned.AddRange(retained);
                        if (tolerancePairs != null)
                            for (int i=0; i<tolerancePairs.Length; i++) if (tolerancePairs[i]>=0)
                            {
                                var copy = (Region)originals[i].Clone();
                                retained.Add(copy); owned.Add(copy);
                            }
                        if (layouts) CheckLayouts(db, tr);
                        var model = (BlockTableRecord)tr.GetObject(SymbolUtilityServices.GetBlockModelSpaceId(db), OpenMode.ForWrite);
                        var existing = model.Cast<ObjectId>().Where(id => IsOwned(tr.GetObject(id, OpenMode.ForRead))).ToArray();
                        if (!ApproveReplacement(db,tr,existing)) return;
                        EnsureApp(db, tr);
                        EnsureLayer(db, tr, Original, 7);
                        EnsureLayer(db, tr, After, 7);
                        EnsureLayer(db, tr, Retained, 3);
                        EnsureLayer(db, tr, Removed, 2);
                        EnsureLayer(db, tr, Added, 6);
                        foreach (var id in existing) tr.GetObject(id, OpenMode.ForWrite).Erase();
                        foreach (var r in originals) AppendBoundary(r, Original, model, tr);
                        foreach (var r in changed) AppendBoundary(r, After, model, tr);
                        foreach (var r in retained) AppendBoundary(r, Retained, model, tr);
                        foreach (var r in demolished) AppendBoundary(r, Removed, model, tr);
                        foreach (var r in constructed) AppendBoundary(r, Added, model, tr);
                        ext = CombinedExtents(originals.Concat(changed));
                        SaveOutputs(db,tr,model);
                        recordReview?.Invoke(tr);
                        tr.Commit();
                        if (recordReview != null) ed.WriteMessage("\n墙体审核已记录，请保存工作 DWG。");
                    }
                    finally { foreach (var obj in owned) obj.Dispose(); }
                }
                if (!layouts)
                {
                    ed.WriteMessage("\n模型空间拆改已生成，未更新布局。涉及结构的变化须专业确认。");
                    return;
                }
                CreateLayouts(db, ext);
                ed.WriteMessage("\n墙体差异及三个布局已生成。请核对保留、拆除和新建边界，涉及结构的变化须专业确认。");
            }
            catch (System.Exception ex) { ed.WriteMessage("\n生成失败：" + ex.Message); }
        }

        static ObjectId[] SelectWalls(Editor ed, string message)
        {
            var options = new PromptSelectionOptions { MessageForAdding = message + "：" };
            var filter = new SelectionFilter(new[] { new Autodesk.AutoCAD.DatabaseServices.TypedValue(0, "LWPOLYLINE") });
            var result = ed.GetSelection(options, filter);
            return result.Status == PromptStatus.OK ? result.Value.GetObjectIds() : null;
        }

        static List<Region> ReadRegions(ObjectId[][] groups, Transaction tr)
        {
            var regions = new List<Region>();
            try
            {
                foreach (var group in groups)
                {
                    var curves = new DBObjectCollection();
                    foreach (var id in group)
                    {
                        var curve = tr.GetObject(id, OpenMode.ForRead);
                        if (group.Length == 1 && curve is Polyline poly && poly.Closed &&
                            Math.Abs(poly.Elevation) <= 1e-6 && (poly.Normal - Vector3d.ZAxis).Length <= 1e-6)
                            curves.Add(poly);
                        else if (group.Length >= 3 && curve is Line line &&
                            line.StartPoint.Z == 0 && line.EndPoint.Z == 0)
                            curves.Add(line);
                        else throw new InvalidOperationException("无效 XY 墙体边界。对象 " + id.Handle);
                    }
                    var created = Region.CreateFromCurves(curves);
                    if (created.Count != 1)
                    {
                        foreach (DBObject obj in created) obj.Dispose();
                        throw new InvalidOperationException("无法生成唯一墙体区域。对象 " + group[0].Handle);
                    }
                    foreach (DBObject obj in created)
                    {
                        var region = obj as Region;
                        if (region == null) { obj.Dispose(); continue; }
                        regions.Add(region);
                    }
                }
                if (regions.Count == 0) throw new InvalidOperationException("没有有效墙体区域。");
                return regions;
            }
            catch { foreach (var r in regions) r.Dispose(); throw; }
        }

        static List<Region> Difference(List<Region> source, List<Region> cutters)
        {
            var result = new List<Region>();
            try
            {
                foreach (var item in source)
                {
                    var remainder = (Region)item.Clone();
                    try
                    {
                        foreach (var cutter in cutters)
                        {
                            if (AreaOrZero(remainder) < 0.000001) break;
                            if (!Overlaps(remainder.GeometricExtents, cutter.GeometricExtents)) continue;
                            using (var copy = (Region)cutter.Clone())
                                remainder.BooleanOperation(BooleanOperationType.BoolSubtract, copy);
                        }
                        if (AreaOrZero(remainder) >= 0.000001) { result.Add(remainder); remainder = null; }
                    }
                    finally { if (remainder != null) remainder.Dispose(); }
                }
                return result;
            }
            catch { foreach (var r in result) r.Dispose(); throw; }
        }

        static double AreaOrZero(Region r)
        {
            try { return Math.Abs(r.Area); }
            catch (Autodesk.AutoCAD.Runtime.Exception) { return 0; }
        }

        static bool Overlaps(Extents3d a, Extents3d b)
        {
            return a.MinPoint.X < b.MaxPoint.X && a.MaxPoint.X > b.MinPoint.X &&
                   a.MinPoint.Y < b.MaxPoint.Y && a.MaxPoint.Y > b.MinPoint.Y;
        }

        static Extents3d CombinedExtents(IEnumerable<Region> regions)
        {
            var iterator = regions.GetEnumerator();
            using (iterator)
            {
                if (!iterator.MoveNext()) throw new InvalidOperationException("缺少墙体范围。");
                var ext = iterator.Current.GeometricExtents;
                while (iterator.MoveNext()) ext.AddExtents(iterator.Current.GeometricExtents);
                return ext;
            }
        }

        static void EnsureApp(Database db, Transaction tr)
        {
            var table = (RegAppTable)tr.GetObject(db.RegAppTableId, OpenMode.ForRead);
            if (table.Has(App)) return;
            table.UpgradeOpen();
            var rec = new RegAppTableRecord { Name = App };
            table.Add(rec); tr.AddNewlyCreatedDBObject(rec, true);
        }

        static void EnsureLayer(Database db, Transaction tr, string name, short color)
        {
            var table = (LayerTable)tr.GetObject(db.LayerTableId, OpenMode.ForRead);
            if (table.Has(name)) return;
            table.UpgradeOpen();
            var rec = new LayerTableRecord { Name = name, Color = Autodesk.AutoCAD.Colors.Color.FromColorIndex(Autodesk.AutoCAD.Colors.ColorMethod.ByAci, color) };
            table.Add(rec); tr.AddNewlyCreatedDBObject(rec, true);
        }

        static bool IsOwned(DBObject obj)
        {
            using (var data = obj.GetXDataForApplication(App)) return data != null;
        }

        static void Mark(DBObject obj)
        {
            using (var data = new ResultBuffer(new TypedValue(1001, App), new TypedValue(1000, "walls"))) obj.XData = data;
        }

        static void AppendBoundary(Region region, string layer, BlockTableRecord model, Transaction tr)
        {
            var parts = new DBObjectCollection();
            region.Explode(parts);
            foreach (DBObject part in parts)
            {
                var entity = part as Entity;
                if (entity == null) { part.Dispose(); continue; }
                entity.SetDatabaseDefaults(model.Database);
                entity.Layer = layer;
                Mark(entity);
                model.AppendEntity(entity);
                tr.AddNewlyCreatedDBObject(entity, true);
            }
        }

        static void CheckLayouts(Database db, Transaction tr)
        {
            var dict = (DBDictionary)tr.GetObject(db.LayoutDictionaryId, OpenMode.ForRead);
            foreach (string name in LayoutNames)
                if (dict.Contains(name) && !IsOwned(tr.GetObject(dict.GetAt(name), OpenMode.ForRead)))
                    throw new InvalidOperationException("布局名称已被其他内容使用：" + name);
        }

        static void CreateLayouts(Database db, Extents3d ext)
        {
            var manager = LayoutManager.Current;
            string previous = manager.CurrentLayout;
            try
            {
                for (int index = 0; index < LayoutNames.Length; index++)
                {
                    var name = LayoutNames[index];
                    bool fresh = !manager.LayoutExists(name);
                    if (fresh) manager.CreateLayout(name);
                    manager.CurrentLayout = name;
                    ConfigureLayout(db, ext, index, fresh);
                }
            }
            finally { manager.CurrentLayout = previous; }
        }

        static void ConfigureLayout(Database db, Extents3d ext, int index, bool fresh)
        {
            using (var tr = db.TransactionManager.StartTransaction())
            {
                var dict = (DBDictionary)tr.GetObject(db.LayoutDictionaryId, OpenMode.ForRead);
                var layers = (LayerTable)tr.GetObject(db.LayerTableId, OpenMode.ForRead);
                var layout = (Layout)tr.GetObject(dict.GetAt(LayoutNames[index]), OpenMode.ForWrite);
                Mark(layout);
                var paper = (BlockTableRecord)tr.GetObject(layout.BlockTableRecordId, OpenMode.ForWrite);
                foreach (ObjectId id in paper.Cast<ObjectId>().ToArray())
                {
                    var obj = tr.GetObject(id, OpenMode.ForRead);
                    if (IsOwned(obj) || (fresh && obj is Viewport initial && initial.Number > 1)) tr.GetObject(id, OpenMode.ForWrite).Erase();
                }
                var vp = new Viewport();
                vp.SetDatabaseDefaults(db);
                vp.CenterPoint = new Point3d(150, 105, 0);
                vp.Width = 270; vp.Height = 180;
                paper.AppendEntity(vp); tr.AddNewlyCreatedDBObject(vp, true);
                vp.ViewDirection = Vector3d.ZAxis;
                vp.ViewTarget = Point3d.Origin;
                vp.ViewCenter = new Point2d((ext.MinPoint.X + ext.MaxPoint.X) / 2, (ext.MinPoint.Y + ext.MaxPoint.Y) / 2);
                double viewHeight = Math.Max(ext.MaxPoint.Y - ext.MinPoint.Y, (ext.MaxPoint.X - ext.MinPoint.X) * 180 / 270) * 1.15;
                vp.ViewHeight = Math.Max(1, viewHeight);
                vp.On = true;
                var keep = new HashSet<string> { index == 2 ? After : Original };
                if (index == 1) keep.Add(Removed);
                if (index == 2) keep.Add(Added);
                var freeze = new ObjectIdCollection();
                foreach (ObjectId id in layers)
                {
                    var layer = (LayerTableRecord)tr.GetObject(id, OpenMode.ForRead);
                    if (!keep.Contains(layer.Name)) freeze.Add(id);
                }
                vp.FreezeLayersInViewport(freeze.GetEnumerator());
                Mark(vp);
                tr.Commit();
            }
        }
    }
}
