using System;
using System.Linq;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using Autodesk.AutoCAD.DatabaseServices;

namespace InteriorCad
{
    public partial class WallCommands
    {
        const string StampKey = "IC_WALL_OUTPUT_V1";

        static string Stamp(Entity e)
        {
            using (var stream=new MemoryStream())
            using (var w=new BinaryWriter(stream))
            using (var sha=SHA256.Create())
            {
                w.Write(e.GetType().Name);
                w.Write(e.Layer);
                w.Write(e.Color.ToString());
                w.Write(e.Linetype);
                w.Write(e.LinetypeScale);
                w.Write((int)e.LineWeight);
                w.Write(e.Visible);
                if (e is Curve c)
                {
                    foreach (double t in new[]{0.0,0.25,0.5,0.75,1.0})
                    {
                        var p=c.GetPointAtParameter(c.StartParam+(c.EndParam-c.StartParam)*t);
                        w.Write(p.X); w.Write(p.Y); w.Write(p.Z);
                    }
                }
                w.Flush();
                return e.Handle+"|"+Convert.ToBase64String(sha.ComputeHash(stream.ToArray()));
            }
        }

        static HashSet<string> OutputRows(Transaction tr,IEnumerable<ObjectId> ids)
        {
            return new HashSet<string>(ids.Select(id=>Stamp((Entity)tr.GetObject(id,OpenMode.ForRead))));
        }

        static bool ApproveReplacement(Database db, Transaction tr,ObjectId[] ids)
        {
            var dict=(DBDictionary)tr.GetObject(db.NamedObjectsDictionaryId,OpenMode.ForRead);
            var prior=new HashSet<string>();
            if (dict.Contains(StampKey))
            {
                var record=(Xrecord)tr.GetObject(dict.GetAt(StampKey),OpenMode.ForRead);
                using (var data=record.Data)
                    if (data!=null) foreach (TypedValue v in data) prior.Add((string)v.Value);
            }
            if (prior.Count==0 && ids.Length==0) return true;
            var current=OutputRows(tr,ids);
            var ed=Autodesk.AutoCAD.ApplicationServices.Application.DocumentManager.MdiActiveDocument.Editor;
            if (!current.SetEquals(prior))
            {
                var changed=prior.Except(current).Concat(current.Except(prior))
                    .Select(s=>s.Split('|')[0]).Distinct().ToArray();
                ed.WriteMessage("\n墙体结果冲突：修改、删除、复制或缺少基线，共 "+changed.Length+
                    " 项。工作句柄 "+string.Join(", ",changed.Take(30)));
            }
            var prompt=new Autodesk.AutoCAD.EditorInput.PromptKeywordOptions(
                "\n覆盖已有墙体结果及人工修改？选 No 保留当前图形 [Yes/No]", "Yes No");
            prompt.Keywords.Default="No";
            prompt.AllowNone=true;
            var result=ed.GetKeywords(prompt);
            return result.Status==Autodesk.AutoCAD.EditorInput.PromptStatus.OK && result.StringResult=="Yes";
        }

        static void SaveOutputs(Database db,Transaction tr,BlockTableRecord model)
        {
            var dict=(DBDictionary)tr.GetObject(db.NamedObjectsDictionaryId,OpenMode.ForRead);
            Xrecord record;
            if (dict.Contains(StampKey)) record=(Xrecord)tr.GetObject(dict.GetAt(StampKey),OpenMode.ForWrite);
            else
            {
                dict.UpgradeOpen();
                record=new Xrecord();
                dict.SetAt(StampKey,record);
                tr.AddNewlyCreatedDBObject(record,true);
            }
            var ids=model.Cast<ObjectId>().Where(id=>!id.IsErased && IsOwned(tr.GetObject(id,OpenMode.ForRead)));
            using (var data=new ResultBuffer(OutputRows(tr,ids).Select(s=>new TypedValue(1,s)).ToArray()))
                record.Data=data;
        }
    }
}
