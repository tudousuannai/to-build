"""Offline runner for a registered drawing and reviewed local profile."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from review_masks import review
from proof import proof


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export(src, root, profile, console):
    if not console.is_file() or console.name.lower()!="accoreconsole.exe" or "trueview" in str(console).lower():
        raise ValueError("请配置完整 AutoCAD 的 accoreconsole.exe")
    x0,y0,x1,y1 = profile["window"]
    if not all(type(v) in (float,int) for v in (x0,y0,x1,y1)) or not (x0<x1 and y0<y1):
        raise ValueError("选区无效")
    ids = profile["handles"]
    if not ids or not all(h and set(h)<=set("0123456789ABCDEF") for h in ids):
        raise ValueError("家具句柄无效")
    setup = ['(setvar "FILEDIA" 0)','(setvar "BACKGROUNDPLOT" 0)','(setvar "OSMODE" 0)',
             '(setvar "CLAYER" "0")',
             '(defun draw (file lo hi) (command "_.-PLOT" "_Y" "" "PublishToWeb PNG.pc3" (strcat "8K UHD (7680.00 x 4320.00 " (chr 20687) (chr 32032) ")") "_L" "_N" "_W" lo hi "_F" "_C" "_Y" "monochrome.ctb" "_N" "_A" file "_N" "_Y"))']
    def draw(name):
        return f"""(draw "{name}.png" '({x0} {y0}) '({x1} {y1}))"""
    passes = {
        "wall":['(command "_.DXFOUT" "scan.dxf" "")',draw("plan"),'(command "_.ERASE" "_ALL" "_R" (ssget "_X" \'((0 . "HATCH"))) "")',draw("wall")],
        "furniture":['(setq keep (ssadd))']+[f'(ssadd (handent "{h}") keep)' for h in ids]+
                    ['(command "_.ERASE" "_ALL" "_R" keep "")',draw("furniture")]}
    for name,commands in passes.items():
        print("AutoCAD 正在导出",name,flush=True)
        work=root/name
        work.mkdir()
        copy=work/"copy.dwg"
        shutil.copyfile(src,copy)
        if digest(copy)!=profile["sha256"]:
            raise ValueError("源文件版本已变更")
        script=work/"run.scr"
        script.write_text("\n".join(setup+commands+["_.QUIT","_Y","",""]),encoding="ascii")
        with (work/"log.txt").open("wb") as log:
            subprocess.run([str(console),"/isolate","ColorPlanProbe",str(work/"profile"),
                "/i",str(copy),"/s",str(script)],cwd=work,stdout=log,stderr=subprocess.STDOUT,
                timeout=120,check=True)
        if name=="wall":
            from cad_check import check_file
            check_file(work/"scan.dxf",root/"audit.json",profile)
        for layer in (["plan","wall"] if name=="wall" else ["furniture"]):
            shutil.copyfile(work/(layer+".png"),root/(layer+".png"))


def generate(profile_path,source=None,cached=False,debug=False):
    start=time.monotonic()
    base=profile_path.resolve().parent
    profile=json.loads(profile_path.read_text(encoding="utf-8-sig"))
    src=source or Path.home()/profile["source"]
    if src.suffix.lower()!=".dwg" or digest(src)!=profile["sha256"]:
        raise ValueError("图纸版本不匹配，需重新核对选区与标记")
    output=base/"成品"
    output.mkdir(exist_ok=True)
    temp=None
    if debug:
        root=Path(tempfile.mkdtemp(prefix="debug-",dir=base))
        print("调试目录",root)
    else:
        temp=tempfile.TemporaryDirectory(dir=base)
        root=Path(temp.name)
    try:
        if cached:
            for name in ("plan","wall","furniture"):
                shutil.copyfile(base/"registered"/(name+".png"),root/(name+".png"))
        else:
            export(src,root,profile,Path(profile["console"]))
        if digest(src)!=profile["sha256"]:
            raise ValueError("源图发生变化，停止发布")
        for name,expected in profile["exports"].items():
            if digest(root/(name+".png"))!=expected:
                raise ValueError(name+" 出图与复核版本不符，请用 --debug 检查")
        print("正在检查轮廓并渲染",flush=True)
        annotations=json.loads((base/"marks4.json").read_text(encoding="utf8"))
        folder=review(root,annotations)
        result=proof(folder,base/"style.json")
        stage=root/"交付"
        stage.mkdir()
        shutil.copyfile(result/"proof.jpg",stage/(src.stem+"_彩平图.jpg"))
        shutil.copyfile(result/"preview.png",stage/"预览.png")
        report=json.loads((result/"report.json").read_text(encoding="utf8"))
        if (root/"audit.json").is_file():
            audit=json.loads((root/"audit.json").read_text(encoding="utf8"))
            report["cad_warnings"]=audit["warnings"]
        report.update(seconds=round(time.monotonic()-start,2),cached=cached,source_sha256=profile["sha256"],
                      note="已套用人工复核区域，请检查窗沿、植物、家具和厨卫分界。")
        (stage/"检查记录.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
        dest=output/(time.strftime("%Y%m%d-%H%M%S-")+root.name[-6:])
        stage.rename(dest)
        print("已生成，需复核",dest,report["seconds"],"秒")
        return dest
    finally:
        if temp:
            temp.cleanup()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--profile",type=Path,default=Path(__file__).parent/"local/real01/profile.json")
    parser.add_argument("--source",type=Path)
    parser.add_argument("--cached",action="store_true")
    parser.add_argument("--debug",action="store_true")
    parser.add_argument("--show",action="store_true")
    args=parser.parse_args()
    try:
        dest=generate(args.profile,args.source,args.cached,args.debug)
        if args.show:
            os.startfile(dest)
    except Exception as exc:
        print("生成失败",exc)
        sys.exit(1)
