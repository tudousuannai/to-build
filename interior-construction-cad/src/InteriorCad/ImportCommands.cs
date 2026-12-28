using System;
using System.IO;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Runtime;

namespace InteriorCad
{
    public class ImportCommands
    {
        [CommandMethod("ICIMPORT")]
        public void Import()
        {
            var doc = Application.DocumentManager.MdiActiveDocument;
            var ed = doc.Editor;
            var target = doc.Database;
            var first = AskPath(ed, "\n输入原始墙体 DWG/DXF 完整路径");
            if (first == null) return;
            var second = AskPath(ed, "\n输入改后布置 DWG/DXF 完整路径");
            if (second == null) return;
            try
            {
                string workingPath = string.IsNullOrWhiteSpace(target.Filename) ? null : Path.GetFullPath(target.Filename);
                if (string.Equals(Path.GetFullPath(first), Path.GetFullPath(second), StringComparison.OrdinalIgnoreCase) ||
                    string.Equals(Path.GetFullPath(first), workingPath, StringComparison.OrdinalIgnoreCase) ||
                    string.Equals(Path.GetFullPath(second), workingPath, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException("请在独立的工作图中导入两份不同的源图。");
                if (target.Insunits != UnitsValue.Millimeters)
                    throw new InvalidOperationException("工作图的单位须为毫米。");
                using (var original = new Database(false, true))
                using (var after = new Database(false, true))
                {
                    var left = ReadSource(original, first, "原始");
                    var right = ReadSource(after, second, "改后");
                    if (left.MaxPoint.X < right.MinPoint.X || right.MaxPoint.X < left.MinPoint.X ||
                        left.MaxPoint.Y < right.MinPoint.Y || right.MaxPoint.Y < left.MinPoint.Y)
                        throw new InvalidOperationException("两图模型的 XY 范围不相交，请核对坐标。未自动平移");
                    CheckPrefix(target, "IC-IN-原始-");
                    CheckPrefix(target, "IC-IN-改后-");
                    ImportModel(original, target, first, "IC-IN-原始-");
                    ImportModel(after, target, second, "IC-IN-改后-");
                }
                ed.WriteMessage("\n已按原坐标导入两份模型。请运行 ICWALLS 选择墙体闭合边界。");
            }
            catch (System.Exception ex) { ed.WriteMessage("\n导入失败：" + ex.Message + "。如已导入第一份，请撤销或重新使用空白工作图。"); }
        }

        static string AskPath(Editor ed, string message)
        {
            var result = ed.GetString(new PromptStringOptions(message + "：") { AllowSpaces = true });
            return result.Status == PromptStatus.OK ? result.StringResult.Trim().Trim('"') : null;
        }

        static void CheckPrefix(Database target, string prefix)
        {
            using (var tr = target.TransactionManager.StartOpenCloseTransaction())
            {
                var table = (LayerTable)tr.GetObject(target.LayerTableId, OpenMode.ForRead);
                foreach (ObjectId id in table)
                    if (((LayerTableRecord)tr.GetObject(id, OpenMode.ForRead)).Name.StartsWith(prefix, StringComparison.Ordinal))
                        throw new InvalidOperationException("工作图已含导入图层 " + prefix);
                var blocks = (BlockTable)tr.GetObject(target.BlockTableId, OpenMode.ForRead);
                foreach (ObjectId id in blocks)
                    if (((BlockTableRecord)tr.GetObject(id, OpenMode.ForRead)).Name.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                        throw new InvalidOperationException("工作图已含导入块 " + prefix);
            }
        }

        static Extents3d ReadSource(Database db, string path, string role)
        {
            try
            {
                switch (Path.GetExtension(path).ToLowerInvariant())
                {
                    case ".dwg":
                        db.ReadDwgFile(path, FileOpenMode.OpenForReadAndReadShare, true, null);
                        db.CloseInput(true);
                        break;
                    case ".dxf":
                        db.DxfIn(path, null);
                        break;
                    default: throw new InvalidOperationException("仅支持 DWG 和 DXF");
                }
                if (db.Insunits != UnitsValue.Millimeters)
                    throw new InvalidOperationException("单位须为毫米，当前为 " + db.Insunits);
                Extents3d? bounds = null;
                using (var tr = db.TransactionManager.StartTransaction())
                {
                    var model = (BlockTableRecord)tr.GetObject(SymbolUtilityServices.GetBlockModelSpaceId(db), OpenMode.ForRead);
                    foreach (ObjectId id in model)
                    {
                        var box = ((Entity)tr.GetObject(id, OpenMode.ForRead)).Bounds;
                        if (!box.HasValue) continue;
                        var union = bounds ?? box.Value;
                        union.AddExtents(box.Value);
                        bounds = union;
                    }
                }
                return bounds ?? throw new InvalidOperationException("模型空间无可定位实体");
            }
            catch (System.Exception e)
            {
                throw new InvalidOperationException(role + "图 " + path + "：" + e.Message, e);
            }
        }

        static void ImportModel(Database source, Database target, string path, string prefix)
        {
            var ids = new ObjectIdCollection();
            var metadata = new System.Collections.Generic.Dictionary<ObjectId, string[]>();
            path = Path.GetFullPath(path);
            using (var tr = source.TransactionManager.StartTransaction())
            {
                var model = (BlockTableRecord)tr.GetObject(SymbolUtilityServices.GetBlockModelSpaceId(source), OpenMode.ForRead);
                foreach (ObjectId id in model)
                {
                    var entity = (Entity)tr.GetObject(id, OpenMode.ForRead);
                    ids.Add(id);
                    metadata.Add(id, new[] { "v1", prefix, path, id.Handle.ToString(),
                        entity.Layer, (entity as BlockReference)?.Name ?? "", "mm", "WCS-identity" });
                }
                // Namespace definitions in the in-memory copy before cloning. Preserve original names in metadata.
                var blocks = (BlockTable)tr.GetObject(source.BlockTableId, OpenMode.ForRead);
                var definitions = new System.Collections.Generic.List<BlockTableRecord>();
                foreach (ObjectId id in blocks)
                {
                    var block = (BlockTableRecord)tr.GetObject(id, OpenMode.ForRead);
                    if (!block.IsLayout && !block.IsAnonymous && !block.IsDependent && !block.IsFromExternalReference)
                        definitions.Add(block);
                }
                definitions.Sort((a,b) => b.Name.Length.CompareTo(a.Name.Length));
                foreach (var block in definitions)
                {
                    block.UpgradeOpen();
                    block.Name = prefix + block.Name;
                }
                var layers = (LayerTable)tr.GetObject(source.LayerTableId, OpenMode.ForRead);
                foreach (ObjectId id in layers)
                {
                    var layer = (LayerTableRecord)tr.GetObject(id, OpenMode.ForRead);
                    if (layer.Name == "0" || layer.Name == "Defpoints" || layer.IsDependent) continue;
                    layer.UpgradeOpen();
                    layer.Name = SymbolUtilityServices.RepairSymbolName(prefix + layer.Name, false);
                }
                tr.Commit();
            }
            var mapping = new IdMapping();
            source.WblockCloneObjects(ids, SymbolUtilityServices.GetBlockModelSpaceId(target), mapping, DuplicateRecordCloning.Ignore, false);
            using (var tr = target.TransactionManager.StartTransaction())
            {
                var layers = (LayerTable)tr.GetObject(target.LayerTableId, OpenMode.ForRead);
                if (!layers.Has(prefix + "0"))
                {
                    layers.UpgradeOpen();
                    var layer = new LayerTableRecord { Name = prefix + "0" };
                    layers.Add(layer); tr.AddNewlyCreatedDBObject(layer, true);
                }
                foreach (IdPair pair in mapping)
                {
                    if (!pair.IsCloned || pair.Value.IsNull || !metadata.TryGetValue(pair.Key, out var fields)) continue;
                    var ent = tr.GetObject(pair.Value, OpenMode.ForRead) as Entity;
                    if (ent == null || ent.OwnerId != SymbolUtilityServices.GetBlockModelSpaceId(target)) continue;
                    ent.UpgradeOpen();
                    if (fields[4] == "0" || fields[4].Equals("Defpoints", StringComparison.OrdinalIgnoreCase))
                        ent.Layer = prefix + "0";
                    if (ent.ExtensionDictionary.IsNull) ent.CreateExtensionDictionary();
                    var dict = (DBDictionary)tr.GetObject(ent.ExtensionDictionary, OpenMode.ForWrite);
                    var record = new Xrecord();
                    dict.SetAt("IC_SOURCE_V1", record);
                    tr.AddNewlyCreatedDBObject(record, true);
                    using (var data = new ResultBuffer(Array.ConvertAll(fields, value => new TypedValue((int)DxfCode.Text, value))))
                        record.Data = data;
                }
                tr.Commit();
            }
        }
    }
}
