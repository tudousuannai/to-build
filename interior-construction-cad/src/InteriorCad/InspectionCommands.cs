using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Runtime;

namespace InteriorCad
{
    public class InspectionCommands
    {
        [CommandMethod("ICINSPECT")]
        public void Inspect()
        {
            var doc = Application.DocumentManager.MdiActiveDocument;
            var db = doc.Database;
            var report = new StringBuilder();
            report.AppendLine("Drawing\t" + db.Filename);
            report.AppendLine("Units\t" + db.Insunits);
            using (var tr = db.TransactionManager.StartOpenCloseTransaction())
            {
                var layers = (LayerTable)tr.GetObject(db.LayerTableId, OpenMode.ForRead);
                report.AppendLine("LAYERS\nName\tColor\tLinetypeId\tLineweight\tOff\tFrozen");
                foreach (ObjectId id in layers)
                {
                    var layer = (LayerTableRecord)tr.GetObject(id, OpenMode.ForRead);
                    var lt = (LinetypeTableRecord)tr.GetObject(layer.LinetypeObjectId, OpenMode.ForRead);
                    report.AppendLine(string.Join("\t", layer.Name, layer.Color.ColorIndex.ToString(), lt.Name,
                        layer.LineWeight.ToString(), layer.IsOff.ToString(), layer.IsFrozen.ToString()));
                }
                var layouts = (DBDictionary)tr.GetObject(db.LayoutDictionaryId, OpenMode.ForRead);
                report.AppendLine("LAYOUTS\nName\tTabOrder\tModel\tEntities");
                foreach (DBDictionaryEntry entry in layouts)
                {
                    var layout = (Layout)tr.GetObject(entry.Value, OpenMode.ForRead);
                    var space = (BlockTableRecord)tr.GetObject(layout.BlockTableRecordId, OpenMode.ForRead);
                    var counts = new SortedDictionary<string, int>(StringComparer.Ordinal);
                    foreach (ObjectId id in space)
                    {
                        var ent = tr.GetObject(id, OpenMode.ForRead) as Entity;
                        if (ent == null) continue;
                        string key = ent.Layer + " | " + ent.GetRXClass().DxfName;
                        counts[key] = counts.ContainsKey(key) ? counts[key] + 1 : 1;
                    }
                    report.AppendLine(string.Join("\t", layout.LayoutName, layout.TabOrder.ToString(), layout.ModelType.ToString(),
                        counts.Values.Sum().ToString()));
                    foreach (var pair in counts) report.AppendLine("  " + pair.Key + "\t" + pair.Value);
                }
                report.AppendLine("BLOCKS");
                var blocks = (BlockTable)tr.GetObject(db.BlockTableId, OpenMode.ForRead);
                foreach (ObjectId id in blocks)
                {
                    var block = (BlockTableRecord)tr.GetObject(id, OpenMode.ForRead);
                    if (!block.IsLayout && !block.IsAnonymous && !block.IsFromExternalReference) report.AppendLine(block.Name);
                }
            }
            string path = Path.Combine(Path.GetDirectoryName(db.Filename), "cad-inspection.txt");
            File.WriteAllText(path, report.ToString(), new UTF8Encoding(true));
            doc.Editor.WriteMessage("\nInspection written to " + path);
        }
    }
}
