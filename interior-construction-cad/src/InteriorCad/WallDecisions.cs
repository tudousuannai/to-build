using System;
using System.Linq;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Runtime;

namespace InteriorCad
{
    public partial class WallReview
    {
        const string ReviewKey = "IC_WALL_REVIEW_V1";

        // A selection belongs to this exact set of working entities, including skipped ones.
        static string Signature(Item item, Transaction tr)
        {
            using (var stream = new MemoryStream())
            using (var writer = new BinaryWriter(stream))
            using (var hash = SHA256.Create())
            {
                writer.Write(ReviewKey);
                writer.Write(item.Role);
                writer.Write(item.Reason);
                writer.Write(item.Usable);
                writer.Write(item.Ids.Length);
                foreach (var id in item.Ids.OrderBy(i => i.Handle.Value))
                {
                    var e = (Entity)tr.GetObject(id, OpenMode.ForRead);
                    writer.Write(id.Handle.Value);
                    writer.Write(e.Layer);
                    foreach (var part in Source(e,tr)) writer.Write(part);
                    if (e is Polyline p)
                    {
                        writer.Write("P");
                        writer.Write(p.Closed);
                        writer.Write(p.Elevation);
                        writer.Write(p.Normal.X); writer.Write(p.Normal.Y); writer.Write(p.Normal.Z);
                        writer.Write(p.NumberOfVertices);
                        for (int i=0; i<p.NumberOfVertices; i++)
                        {
                            var v = p.GetPoint2dAt(i);
                            writer.Write(v.X); writer.Write(v.Y);
                            writer.Write(p.GetBulgeAt(i));
                            writer.Write(p.GetStartWidthAt(i)); writer.Write(p.GetEndWidthAt(i));
                        }
                    }
                    else if (e is Line l)
                    {
                        writer.Write("L");
                        foreach (var v in new[] {l.StartPoint,l.EndPoint})
                        {
                            writer.Write(v.X); writer.Write(v.Y); writer.Write(v.Z);
                        }
                    }
                    else writer.Write(e.GetType().Name);
                }
                writer.Flush();
                return Convert.ToBase64String(hash.ComputeHash(stream.ToArray()));
            }
        }

        static void SaveReview(Database db, Transaction tr, Item[] items, HashSet<ObjectId> chosen)
        {
            var dict = (DBDictionary)tr.GetObject(db.NamedObjectsDictionaryId,OpenMode.ForRead);
            Xrecord record;
            if (dict.Contains(ReviewKey))
                record = (Xrecord)tr.GetObject(dict.GetAt(ReviewKey),OpenMode.ForWrite);
            else
            {
                dict.UpgradeOpen();
                record = new Xrecord();
                dict.SetAt(ReviewKey,record);
                tr.AddNewlyCreatedDBObject(record,true);
            }
            var rows = items.Select(i => new TypedValue((int)DxfCode.Text,
                (chosen.Contains(i.Ids[0]) ? "Y" : "N") + Signature(i,tr))).ToArray();
            using (var data = new ResultBuffer(rows)) record.Data = data;
        }

        static HashSet<ObjectId> LoadReview(Database db, Transaction tr, Item[] items)
        {
            var dict = (DBDictionary)tr.GetObject(db.NamedObjectsDictionaryId,OpenMode.ForRead);
            if (!dict.Contains(ReviewKey))
                throw new InvalidOperationException("没有审核记录，请先运行 ICWALLMODEL。");
            var record = (Xrecord)tr.GetObject(dict.GetAt(ReviewKey),OpenMode.ForRead);
            var rows = new HashSet<string>(StringComparer.Ordinal);
            const string invalid = "审核已失效，请运行 ICWALLMODEL 重新确认。";
            using (var data = record.Data)
            {
                if (data == null) throw new InvalidOperationException(invalid);
                foreach (TypedValue row in data)
                    if (!(row.Value is string text) || !rows.Add(text)) throw new InvalidOperationException(invalid);
            }
            var chosen = new HashSet<ObjectId>();
            foreach (var item in items)
            {
                var key = Signature(item,tr);
                if (rows.Remove("N"+key)) continue;
                if (!item.Usable || !rows.Remove("Y"+key))
                    throw new InvalidOperationException(item.Description+" "+invalid);
                chosen.Add(item.Ids[0]);
            }
            if (rows.Count != 0) throw new InvalidOperationException(invalid);
            return chosen;
        }

        [CommandMethod("ICWALLREUSE")]
        public void Reuse() { Run(true,false,true); }
    }
}
