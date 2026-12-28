using System;
using System.Globalization;
using System.Linq;
using System.Text;
using System.Windows.Forms;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Runtime;

namespace InteriorCad
{
    public class BriefCommand
    {
        const string Key="IC_REQUIREMENTS_V1";

        [CommandMethod("ICBRIEF")]
        public void Open()
        {
            var doc=Autodesk.AutoCAD.ApplicationServices.Application.DocumentManager.MdiActiveDocument;
            var db=doc.Database; RequirementHistory history=new RequirementHistory();
            try
            {
                using (var tr=db.TransactionManager.StartTransaction())
                {
                    var dict=(DBDictionary)tr.GetObject(db.NamedObjectsDictionaryId,OpenMode.ForRead);
                    if (dict.Contains(Key))
                    {
                        var record=tr.GetObject(dict.GetAt(Key),OpenMode.ForRead) as Xrecord;
                        if (record==null) throw new InvalidOperationException("需求记录类型无效。");
                        using (var data=record.Data)
                        {
                            var values=data?.AsArray().Select(v=>v.Value as string).ToArray();
                            if (values==null || values.Length<2 || values[0]!="IC_BRIEF_V1")
                                throw new InvalidOperationException("需求记录格式无效。");
                            history=RequirementHistory.FromXml(Encoding.UTF8.GetString(Convert.FromBase64String(string.Concat(values.Skip(1)))));
                        }
                    }
                }
                using (var form=new BriefForm(history))
                    if (Autodesk.AutoCAD.ApplicationServices.Application.ShowModalDialog(form)!=DialogResult.OK) return;
                string encoded=Convert.ToBase64String(Encoding.UTF8.GetBytes(history.ToXml()));
                var chunks=Enumerable.Range(0,(encoded.Length+239)/240)
                    .Select(i=>new TypedValue((int)DxfCode.Text,encoded.Substring(i*240,Math.Min(240,encoded.Length-i*240)))).ToList();
                chunks.Insert(0,new TypedValue((int)DxfCode.Text,"IC_BRIEF_V1"));
                using (var tr=db.TransactionManager.StartTransaction())
                {
                    var dict=(DBDictionary)tr.GetObject(db.NamedObjectsDictionaryId,OpenMode.ForRead);
                    Xrecord record;
                    if (dict.Contains(Key)) record=(Xrecord)tr.GetObject(dict.GetAt(Key),OpenMode.ForWrite);
                    else
                    {
                        dict.UpgradeOpen(); record=new Xrecord(); dict.SetAt(Key,record); tr.AddNewlyCreatedDBObject(record,true);
                    }
                    using (var data=new ResultBuffer(chunks.ToArray())) record.Data=data;
                    tr.Commit();
                }
                doc.Editor.WriteMessage("\n需求历史已写入工作图，请保存 DWG。");
            }
            catch (System.Exception ex) { doc.Editor.WriteMessage("\n需求面板失败："+ex.Message); }
        }
    }

    sealed class BriefForm : Form
    {
        readonly RequirementHistory history;
        readonly TextBox input=new TextBox { Multiline=true, Height=75, Dock=DockStyle.Top, ScrollBars=ScrollBars.Vertical };
        readonly DataGridView grid=new DataGridView { Dock=DockStyle.Fill, AllowUserToAddRows=false,
            AllowUserToDeleteRows=false, SelectionMode=DataGridViewSelectionMode.FullRowSelect, MultiSelect=false, AutoSizeColumnsMode=DataGridViewAutoSizeColumnsMode.DisplayedCells };
        readonly string[] fields={"编号","房间","对象","数量","位置","高度毫米","高度基准","用途","连接","分组","状态","原文","来源"};

        public BriefForm(RequirementHistory history)
        {
            this.history=history; Text="施工文字要求"; Width=1100; Height=540;
            var top=new Panel { Dock=DockStyle.Top, Height=110 };
            var parse=new Button { Text="解析文字", Dock=DockStyle.Bottom, Height=30 };
            top.Controls.Add(input); top.Controls.Add(parse);
            foreach (var field in fields) grid.Columns.Add(field,field);
            foreach (int i in new[] {0,10,11,12}) grid.Columns[i].ReadOnly=true;
            var bottom=new FlowLayoutPanel { Dock=DockStyle.Bottom, Height=42 };
            var confirm=new Button { Text="确认所选" }; var save=new Button { Text="保存到工作图" }; var cancel=new Button { Text="取消" };
            bottom.Controls.AddRange(new Control[] {confirm,save,cancel});
            Controls.Add(grid); Controls.Add(bottom); Controls.Add(top);
            parse.Click+=(s,e)=> Guard(()=>{
                ApplyRows();
                foreach (var row in RequirementParser.Parse(input.Text,Guid.NewGuid().ToString("N"))) history.Add(row);
                input.Clear(); RefreshRows();
            });
            confirm.Click+=(s,e)=>Guard(()=>{
                string id=grid.CurrentRow?.Tag as string; ApplyRows();
                if (id==null) return;
                history.Confirm(id); RefreshRows();
            });
            save.Click+=(s,e)=>Guard(()=>{ if (!string.IsNullOrWhiteSpace(input.Text))
                    throw new InvalidOperationException("请先解析或清空尚未处理的文字。");
                ApplyRows(); DialogResult=DialogResult.OK; Close(); });
            cancel.Click+=(s,e)=>{ DialogResult=DialogResult.Cancel; Close(); };
            RefreshRows();
        }

        void Guard(Action action)
        {
            try { action(); }
            catch (System.Exception ex) { MessageBox.Show(this,ex.Message,"需求检查"); }
        }

        void RefreshRows()
        {
            grid.Rows.Clear();
            foreach (var id in history.Ids)
            {
                var d=history.Read(id).Last();
                int i=grid.Rows.Add(id,d.Room,d.ObjectType,d.Quantity,d.Location,
                    d.HeightMm?.ToString("R",CultureInfo.InvariantCulture),d.HeightReference,d.Purpose,d.Connection,d.Grouping,
                    "v"+d.Version+" "+(d.Confirmed ? "已确认" : "待确认 "+string.Join("，",d.Issues)),d.Text,d.Source);
                grid.Rows[i].Tag=id;
            }
        }

        void ApplyRows()
        {
            grid.EndEdit();
            foreach (DataGridViewRow row in grid.Rows)
            {
                string id=(string)row.Tag;
                string val(int i) => Convert.ToString(row.Cells[i].Value,CultureInfo.InvariantCulture)?.Trim() ?? "";
                string optional(int i) => val(i).Length==0 ? null : val(i);
                int? quantity=null; double? height=null;
                if (val(3).Length>0) quantity=int.Parse(val(3),CultureInfo.InvariantCulture);
                if (val(5).Length>0) height=double.Parse(val(5),CultureInfo.InvariantCulture);
                var old=history.Read(id).Last();
                if (old.Room==optional(1) && old.ObjectType==optional(2) && old.Quantity==quantity && old.Location==optional(4) &&
                    old.HeightMm==height && old.HeightReference==optional(6) && old.Purpose==optional(7) &&
                    old.Connection==optional(8) && old.Grouping==optional(9)) continue;
                history.Edit(id,d=>{ d.Room=optional(1); d.ObjectType=optional(2); d.Quantity=quantity; d.Location=optional(4);
                    d.HeightMm=height; d.HeightReference=optional(6); d.Purpose=optional(7); d.Connection=optional(8); d.Grouping=optional(9); });
            }
        }
    }
}
