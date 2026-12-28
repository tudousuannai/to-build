"""Interactive offline entry point for local survey projects."""
from datetime import datetime
import json
import math
from pathlib import Path
from tempfile import mkdtemp
from uuid import uuid4

from .delivery import export_bundle
from .dxf import export_preview
from .project_state import confirm, load, new_state, save, solve_current

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("东西净宽", "南北净深", "南墙厚", "东墙厚", "北墙厚", "西墙厚")


def read_path():
    return Path(input("请输入文件路径，可拖入文件后按回车：").strip().strip('"')).resolve(strict=True)


def collect(mode):
    if mode == "3":
        path = read_path()
    else:
        path = ROOT / "examples" / ("rectangle.json" if mode == "1" else "step-opening.json")
    project = json.loads(path.read_text(encoding="utf-8-sig"))
    if mode == "1":
        project.pop("sketch", None)
        for label, row in zip(FIELDS, project["measurements"], strict=True):
            value = float(input(label + "（毫米）："))
            if not math.isfinite(value) or value <= 0:
                raise ValueError("尺寸必须为正数，单位为毫米")
            row["value_mm"] = value
    return project


def run(root):
    print("量房求解器  |  1 矩形房间   2 阶梯房演示   3 导入量房 JSON   4 继续复核")
    mode = input("请选择 1–4：").strip()
    if mode == "4":
        path = read_path()
        state = load(path)
        folder = path.parent
        source = folder / "input.json"
        if path.name != "review.json" or state["sketch_ref"] != str(source):
            raise ValueError("请选择本工具生成的原目录中的 review.json")
        original = state["revisions"][state["current_revision"]]
        if json.loads(source.read_text(encoding="utf8")) != original:
            raise ValueError("输入记录已改变，请用选项 3 重新求解")
        if (folder / "delivery").exists():
            raise ValueError("本次结果已经出图，请查看 delivery 目录")
    elif mode in ("1", "2", "3"):
        project = collect(mode)
        root = root.resolve()
        root.mkdir(parents=True, exist_ok=True)
        folder = Path(mkdtemp(dir=root, prefix=datetime.now().strftime("%Y%m%d-%H%M%S-")))
        source = folder / "input.json"
        source.write_text(json.dumps(project, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf8")
        print("本次目录", folder)
        state = solve_current(new_state(project, sketch_ref=str(source)))
        save(folder / "review.json", state)
    else:
        raise ValueError("请使用菜单中的编号")

    result = state["candidates"][state["current_candidate"]]["result"]
    print("状态", result["status"], "｜单位 mm｜实测 → 候选值，偏差及等级")
    for row in result.get("measurements", []):
        print(row["id"], row.get("value_mm"), "→", row.get("candidate_mm"),
              row.get("residual_mm"), row.get("severity"))
    for diagnostic in result.get("diagnostics", []):
        print(diagnostic)
    if result["status"] in ("candidate", "underdetermined"):
        preview = folder / "preview.dxf"
        if mode == "4":
            preview = folder / f"preview-{uuid4().hex[:12]}.dxf"
        export_preview(result, preview)
        print("请打开预览核对", preview)
    if not result.get("review_ready") or result["status"] != "candidate":
        print("当前结果需补充或修正测量，已保留复核记录。")
        return folder
    if input("核对无误后输入 YES 确认出图，直接回车保留预览：").strip() == "YES":
        approved = confirm(state, state["current_candidate"])
        target = export_bundle(approved, source, folder / "delivery")
        print("已生成图纸、项目和报告", target)
    return folder


if __name__ == "__main__":
    try:
        run(ROOT / "jobs")
    except (OSError, ValueError, KeyError, TypeError, EOFError) as error:
        print("操作未完成，请检查输入和目录。", error)
        raise SystemExit(1)
