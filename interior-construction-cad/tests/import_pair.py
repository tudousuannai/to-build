"""Synthetic ICIMPORT regression. Run from the repository root on Windows."""
import hashlib
import sys
import shutil
import re
import subprocess
import tempfile
from pathlib import Path
import ezdxf

def fixture(path, end, offset=0, units=4):
    doc = ezdxf.new("R2018", units=units)
    doc.layers.new("WALL")
    doc.layers.new("WALL-OPEN")
    doc.modelspace().add_lwpolyline(
        [(offset+x,y) for x,y in [(0,0),(end,0),(end,200),(0,200)]],
        close=True, dxfattribs={"layer":"WALL"})
    for layer in ["家具", "柜体", "UNKNOWN"]:
        doc.layers.new(layer)
        doc.modelspace().add_lwpolyline([(offset,0),(offset+100,0),(offset+100,80),(offset,80)],
                                      close=True,dxfattribs={"layer":layer})
    doc.modelspace().add_lwpolyline([(offset,0),(offset+100,0),(offset+100,100)],
                                  close=False,dxfattribs={"layer":"WALL-OPEN"})
    with path.open("x", encoding="utf8") as stream:
        doc.write(stream)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

root = Path("artifacts").resolve()
work = Path(tempfile.mkdtemp(dir=root))
for name, args in {"before":(4000,), "after":(3500,), "shift":(3500,9000),
                   "inch":(3500,0,1)}.items():
    fixture(work/(name+".dxf"), *args)
dll = work/"InteriorCad.dll"
shutil.copyfile(root/"InteriorCad.dll",dll)
print(work, flush=True)

def run(label, commands, drawing=None):
    script = work/(label+".scr")
    script.write_text("\n".join(commands),encoding="utf-8-sig")
    profile = work/("profile-"+label)
    try:
        result = subprocess.run([r"F:\AutoCAD 2024\accoreconsole.exe","/isolate",work.name+"-"+label,
                                 str(profile),*(["/i",str(drawing)] if drawing else []),"/s",str(script)],cwd=work,stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT,timeout=150)
    except subprocess.TimeoutExpired as ex:
        (work/(label+"-timeout.txt")).write_text((ex.stdout or b"").decode("utf-16le",errors="replace"), encoding="utf8")
        raise
    log = result.stdout.decode("utf-16le",errors="replace").replace("\x00","")
    (work/(label+".txt")).write_text(log,encoding="utf8")
    print(label,result.returncode,flush=True)
    assert result.returncode == 0, log[-900:]
    return log

layouts = "--layouts" in sys.argv
wall_command = "ICWALLCONFIRM" if layouts else "ICWALLMODEL"
startup = [f'(setvar "TRUSTEDPATHS" "{work.as_posix()}")', '(setvar "INSUNITS" 4)', '(princ (getvar "SECURELOAD"))', '_.NETLOAD', dll.as_posix()]
# Persist both accepted and skipped boundaries, then reopen in a fresh process.
review = work/"review.dwg"
review_sources = [work/"before.dxf",work/"after.dxf"]
review_hashes = list(map(digest,review_sources))
answers = ["Yes","No","No","No"]*2
log = run("record",startup+["ICIMPORT",*map(str,review_sources),"ICWALLMODEL",
                            *answers,"Yes","_.SAVEAS","_2018",str(review),"_.QUIT",""])
assert "墙体审核已记录" in log and review.exists()
saved_hash = digest(review)
log = run("reuse",startup+["ICWALLREUSE","Yes","No","ICWALLREUSE","Yes","Yes",
    '(setq source (ssname (ssget "_X" (list (cons 8 "IC-IN-改后-WALL"))) 0))',
    '_.MOVE','!source','','_non','0,0','_non','0.01,0',
    "ICWALLREUSE","_.QUIT","_Y",""],review)
assert log.count("复用审核：原始 1，改后 1，跳过 6")==2
assert log.count("模型空间拆改已生成")==1
assert "审核已失效" in log and "纳入墙体？" not in log
assert digest(review)==saved_hash and list(map(digest,review_sources))==review_hashes

assert "墙体结果冲突" not in log
log = run("protect",startup+[
    '(setq out (ssget "_X" (list (cons 8 "IC-拆除墙体"))) a (ssname out 0) b (ssname out 1))',
    '_.MOVE','!a','','_non','0,0','_non','10,0',
    '(setq moved (entget a))(entdel b)',
    "ICWALLREUSE","Yes","No",
    '(if (and (equal moved (entget a)) (not (entget b))) (princ "\\nPROTECTED=OK"))',
    "ICWALLREUSE","Yes","Yes","_.QUIT","_Y",""],review)
assert log.count("墙体结果冲突")==2 and "共 2 项" in log, log[-1700:]
assert "\nPROTECTED=OK" in log and log.count("模型空间拆改已生成")==1
assert digest(review)==saved_hash

# Explicit opening spans require matching wall ends on both sides.
for name, old in [("original",True),("modified",False)]:
    doc = ezdxf.new("R2018", units=4)
    for layer in ["WALL","bj-原建筑门","bj-原建筑窗","bj-窗帘"]:
        doc.layers.new(layer)
    model = doc.modelspace()
    for row, gap in enumerate([True,not old,old,True,True]):
        def point(x,y):
            return (5000+y,x) if row==1 else (x,row*1000+y)
        for a,b in ([(0,1200),(2100,4000)] if gap else [(0,4000)]):
            model.add_lwpolyline([point(a,0),point(b,0),point(b,200),point(a,200)],
                                 close=True,dxfattribs={"layer":"WALL"})
        if gap and not (row==3 and old):
            ends = [point(1200,100),point(2100 if row!=4 else 2050,100)]
            model.add_line(*(ends if old else ends[::-1]),
                           dxfattribs={"layer":"bj-原建筑窗" if row==1 else "bj-原建筑门"})
    # Identically named definitions intentionally have different local widths.
    doc.blocks.new("WINDOW_PAIR").add_line((0,0),(900 if old else 450,0))
    doc.blocks.new("DOOR_SWING").add_arc((0,0),900,0,90)
    for row in range(5,10):
        def axis(x,y):
            return (7000+y,x) if row==7 else (x,row*1000+y)
        for a,b in [(0,1200),(2100,4000)]:
            model.add_lwpolyline([axis(a,0),axis(b,0),axis(b,200),axis(a,200)],
                                 close=True,dxfattribs={"layer":"WALL"})
        if row==5:
            model.add_arc(axis(1200,100),900,0,90,dxfattribs={"layer":"bj-原建筑门"})
        elif row==6:
            model.add_blockref("DOOR_SWING",axis(2100,100),dxfattribs={"xscale":-1})
        elif row==7:
            model.add_blockref("WINDOW_PAIR",axis(1200,100),
                               dxfattribs={"rotation":90,"xscale":1 if old else 2})
        elif row==8:
            model.add_arc(axis(1200,100),900,0,45,dxfattribs={"layer":"bj-原建筑门"})
        else:
            model.add_blockref("DOOR_SWING",axis(1200,100),dxfattribs={"yscale":2})
    model.add_line((0,0),(900,0),dxfattribs={"layer":"bj-窗帘"})
    doc.saveas(work/(name+".dxf"))
pair = [work/"original.dxf",work/"modified.dxf"]
hashes = list(map(digest,pair))
log = run("openings",startup+["ICIMPORT",*map(str,pair),"ICOPENINGS","ICOPENINGS","_.QUIT","_Y",""])
assert hashes == list(map(digest,pair))
assert log.count("洞口预览：保留 4，新增 1，取消 1，待确认 7")==2
assert "新增 (5100,1200)-(5100,2100)" in log
assert "取消 (1200,2100)-(2100,2100)" in log
assert "保留 (1200,100)-(2100,100)" in log
for pos in ["(1200,5100)-(2100,5100)","(1200,6100)-(2100,6100)","(7100,1200)-(7100,2100)"]:
    assert log.count("保留 "+pos)==2
assert "非直角" in log and "非等比" in log
assert "专业确认" in log and "源句柄" in log and "对侧" in log

handles = {}
for name,length in [("before",4000),("after",3500),("shift",3500),("inch",3500)]:
    x = 9000 if name=="shift" else 0
    log = run(name, [
        '(setvar "INSUNITS" '+("1" if name=="inch" else "4")+')',
        '_.-LAYER','_Make','WALL','',
        '_.PLINE',f'_non {x},0',f'_non {x+length},0',f'_non {x+length},200',f'_non {x},200','_C',
        '(princ (strcat "\\nSOURCE=" (cdr (assoc 5 (entget (entlast))))))',
        '_.SAVEAS','_2018',str(work/(name+".dwg")),'_.QUIT',''])
    assert (work/(name+".dwg")).exists(), log[-900:]
    handles[name] = re.search(r"(?m)^SOURCE=([A-F0-9]+)",log)[1]

def edges(layer, rect):
    x,y,r,t = rect
    corners = [(x,y),(r,y),(r,t),(x,t),(x,y)]
    return {(layer,tuple(sorted((a,b)))) for a,b in zip(corners,corners[1:])}

def verify(log, expected):
    actual = []
    for layer,x,y,u,v in re.findall(r"(?m)^EDGE=([^|]+)\|([-0-9.]+),([-0-9.]+),([-0-9.]+),([-0-9.]+)",log):
        actual.append((layer,tuple(sorted([(float(x),float(y)),(float(u),float(v))]))))
    assert len(actual)==len(expected) and set(actual)==expected, (actual,expected)
    if layouts:
        assert "\nLAYOUTS=OK" in log
    else:
        assert "模型空间拆改已生成" in log and "\nMODEL=OK" in log

edge_checks = [
    '(defun xy (p) (strcat (rtos (car p) 2 6) "," (rtos (cadr p) 2 6)))',
    '(setq s (ssget "_X" (list (cons 8 "IC-拆除墙体,IC-新建墙体,IC-保留墙体"))) k 0)',
    '(repeat (sslength s) (setq e (entget (ssname s k)) k (1+ k)) (princ (strcat "\\nEDGE=" (cdr (assoc 8 e)) "|" (xy (cdr (assoc 10 e))) "," (xy (cdr (assoc 11 e))))))']
partial = edges("IC-拆除墙体",(3500,0,4000,200)) | edges("IC-保留墙体",(0,0,3500,200))
sources = {p:digest(p) for p in work.iterdir() if p.suffix in (".dxf",".dwg")}
for first,second in [("dwg","dwg"),("dxf","dwg"),("dwg","dxf"),("dxf","dxf")]:
    commands = startup.copy()
    for name in ["inch","shift","after","after"]:
        commands.extend(["ICIMPORT",str(work/("before."+first)),str(work/(name+"."+second)),
                         '(princ (strcat "\\nCOUNT=" (itoa (if (setq s (ssget "_X" \'((0 . "LWPOLYLINE")))) (sslength s) 0))))'])
    for role, name, length in [("原始","before",4000),("改后","after",3500)]:
        ext = first if name=="before" else second
        handle = handles[name] if ext=="dwg" else ezdxf.readfile(work/(name+".dxf")).modelspace()[0].dxf.handle
        commands.extend([
            f'(setq e (entget (ssname (ssget "_X" (list (cons 8 "IC-IN-{role}-WALL"))) 0)))',
            '(setq pts nil)(foreach a e (if (= 10 (car a)) (setq pts (cons (cdr a) pts))))',
            '(setq rec (dictsearch (cdr (assoc 360 e)) "IC_SOURCE_V1"))',
            '(setq fields nil)(foreach a rec (if (= 1 (car a)) (setq fields (cons (cdr a) fields))))',
            f'(if (and (equal (reverse pts) (list (list 0 0) (list {length} 0) (list {length} 200) (list 0 200)) 0.001) '
            f'(equal (reverse fields) (list "v1" "IC-IN-{role}-" "{str(work/(name+"."+ext)).replace(chr(92),chr(92)*2)}" "{handle}" "WALL" "" "mm" "WCS-identity"))) '
            f'(princ "\\nVERIFIED={name}"))'
        ])
    commands += ["ICWALLREVIEW"]
    if first == second == "dwg":
        checks = [
                     '(if (and (= 1 (getvar "TILEMODE")) (dictsearch (cdr (assoc -1 (dictsearch (namedobjdict) "ACAD_LAYOUT"))) "IC-原始墙体图") (dictsearch (cdr (assoc -1 (dictsearch (namedobjdict) "ACAD_LAYOUT"))) "IC-拆除图") (dictsearch (cdr (assoc -1 (dictsearch (namedobjdict) "ACAD_LAYOUT"))) "IC-新建墙体图")) (princ "\\nLAYOUTS=OK"))',
                     *edge_checks]
        if not layouts:
            checks[0] = '(if (and (= 1 (getvar "TILEMODE")) (not (dictsearch (cdr (assoc -1 (dictsearch (namedobjdict) "ACAD_LAYOUT"))) "IC-原始墙体图"))) (princ "\\nMODEL=OK"))'
        commands += [wall_command,"Yes","Yes","Yes"] + checks
    commands += ['_.QUIT' ,'_Y','']
    log = run(first+"-"+second, commands)
    assert all(digest(p)==h for p,h in sources.items())
    extra = [first,second].count("dxf")
    total = str(2+4*extra)
    assert re.findall(r"(?m)^COUNT=(\d+)",log)==["0","0",total,total]
    assert f"墙体候选 2，排除 {2*extra}，待确认 {2*extra}" in log
    assert re.findall(r"(?m)^VERIFIED=(\w+)",log)==["before","after"]
    assert all(msg in log for msg in ["单位须为毫米","范围不相交","已含导入图层"])
    if first == second == "dwg":
        verify(log, partial)

# Paired unordered lines, plus open, branching and crossing components.
for name, end in [("old",4000),("new",3500)]:
    doc = ezdxf.new("R2018", units=4)
    doc.layers.new("WALL")
    def line(a,b):
        doc.modelspace().add_line(a,b,dxfattribs={"layer":"WALL"})
    for x,y in [(0,0),(0,500),(0,1000)]:
        line((end,y),(0,y))
        line((0,y+200),(end,y+200))
        line((0,y),(0,y+200))
        line((end,y+200),(end,y+(0.01 if y==500 else 0)))
    line((0,1000),(-100,1000))
    points = [(0,1500),(300,1700),(0,1700),(300,1500),(0,1500)]
    for a,b in zip(points,points[1:]):
        line(a,b)
    doc.saveas(work/(name+".dxf"))
pair = [work/"old.dxf",work/"new.dxf"]
hashes = list(map(digest,pair))
start = commands[:5]
checks = checks + ["_.QUIT","_Y",""]
log = run("lines",start+["ICIMPORT",*map(str,pair),"ICWALLREVIEW",
    wall_command,"Yes","Yes","Yes"]+checks)
assert hashes == list(map(digest,pair))
assert "墙体候选 2，排除 0，待确认 6" in log
assert "端点未闭合" in log and "分叉" in log and "交叉" in log
verify(log, partial)

# One unchanged, one entirely removed and one entirely new wall.
for name, y in [("existing",500),("planned",1000)]:
    doc = ezdxf.new("R2018", units=4)
    doc.layers.new("WALL")
    for base in [0,y]:
        doc.modelspace().add_lwpolyline([(0,base),(4000,base),(4000,base+200),(0,base+200)],
                                      close=True,dxfattribs={"layer":"WALL"})
    doc.saveas(work/(name+".dxf"))
pair = [work/"existing.dxf",work/"planned.dxf"]
hashes = list(map(digest,pair))
log = run("whole",start+["ICIMPORT",*map(str,pair),wall_command]+["Yes"]*5+checks)
assert hashes == list(map(digest,pair))
verify(log, edges("IC-保留墙体",(0,0,4000,200)) | edges("IC-拆除墙体",(0,500,4000,700))
       | edges("IC-新建墙体",(0,1000,4000,1200)))
