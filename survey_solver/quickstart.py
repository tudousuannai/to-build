"""Interactive offline entry point for local survey projects."""
from datetime import datetime
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import mkdtemp
from uuid import uuid4

from .delivery import export_bundle
from .dxf import export_preview
from .project_state import change_measurement, confirm, load, new_state, save, solve_current

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("东西净宽", "南北净深", "南墙厚", "东墙厚", "北墙厚", "西墙厚")


def read_path():
    return Path(input("请输入文件路径，可拖入文件后按回车：").strip().strip('"')).resolve(strict=True)


def measurement(text):
    try:
        exact = Decimal(text.strip())
    except InvalidOperation as error:
        raise ValueError("请输入毫米数值") from error
    if not exact.is_finite() or exact <= 0:
        raise ValueError("尺寸必须是有限正数")
    if text.strip().isdecimal():
        return int(text)
    value = float(exact)
    if Decimal(str(value)) != exact:
        raise ValueError("该读数无法按输入精度保存，请核对")
    return value


STEP_FIELDS = {
    "M1": "东西净宽",
    "M2": "西南内角至南墙变厚处的距离（锁定）",
    "M3": "西墙厚",
    "M4": "东墙厚",
    "M5": "东西外总宽（未实测直接回车跳过）",
    "M6": "南墙西段厚",
    "M7": "南墙东段厚",
    "M8": "南北净深",
    "M9": "北墙厚",
    "M10": "从南墙分界向东至洞口西边的距离",
    "M11": "洞口净宽",
}


TWO_ROOM_FIELDS = {
    "M1": "西房净宽", "M2": "中间隔墙厚", "M3": "东房净宽",
    "M4": "西外墙厚", "M5": "东外墙厚", "M6": "两房共同净深",
    "M7": "南外墙厚", "M8": "北外墙厚",
    "M9": "西外墙内面到东外墙内面总跨（含隔墙，未独立实测可回车）",
}
THREE_ROOM_FIELDS = {
    "M1": "西房净宽", "M2": "南北向隔墙厚",
    "M3": "东西外墙内面间总跨（含隔墙，锁定）",
    "M4": "西外墙厚", "M5": "东外墙厚",
    "M6": "东南房净深", "M7": "东西向隔墙厚",
    "M8": "南北外墙内面间总跨（含隔墙，锁定）",
    "M9": "南外墙厚", "M10": "北外墙厚",
}


def collect_layout(project, fields, optional=None):
    project["datum"] = {"point": "P1", "x": 0, "y": 0}
    template = {row["id"]: row for row in project["measurements"]}
    readings = []
    for identifier, label in fields.items():
        while True:
            text = input(f"{identifier} {label} [mm]：").strip()
            if not text and identifier == optional:
                break
            try:
                value = measurement(text)
            except ValueError as error:
                print(error)
                continue
            readings.append({**template[identifier], "value_mm": value})
            break
    project["measurements"] = readings


def collect(mode):
    if mode == "3":
        path = read_path()
    else:
        templates = {"1": "rectangle", "2": "step-opening", "6": "step-opening",
                     "7": "two-rooms", "8": "three-rooms"}
        path = ROOT / "examples" / (templates[mode] + ".json")
    project = json.loads(path.read_text(encoding="utf-8-sig"))
    if mode == "1":
        project.pop("sketch", None)
        for label, row in zip(FIELDS, project["measurements"], strict=True):
            row["value_mm"] = measurement(input(label + "（毫米）："))
    elif mode == "6":
        print("南墙内侧齐平，外侧分两段。洞口位于东段，洞深随东段墙厚。")
        print("以西南内角为原点，向东为正。M2 锁定分界位置。")
        collect_layout(project, STEP_FIELDS, "M5")
    elif mode == "7":
        print("西、东两房并排，共用一面南北向隔墙，两房南北内墙面齐平。")
        collect_layout(project, TWO_ROOM_FIELDS, "M9")
    elif mode == "8":
        print("西侧一间，东侧分南北两间。M3、M8 为锁定总跨，均量至外墙内面。")
        collect_layout(project, THREE_ROOM_FIELDS)
    return project


def run(root):
    print("量房求解器  |  1 矩形房间   2 阶梯房演示   3 导入量房 JSON   4 继续复核   5 修正尺寸   6 阶梯房实测")
    print("              7 双房共墙   8 三房 T 形隔墙")
    mode = input("请选择 1–8：").strip()
    if mode in ("4", "5"):
        path = read_path()
        folder = path.parent
        if mode == "5" and path.name == "project.json" and folder.name == "delivery":
            folder = folder.parent
        elif path.name != "review.json":
            raise ValueError("请选择 review.json，修正已出图项目时请选择 delivery 下的 project.json")
        state = load(path)
        source = folder / "input.json"
        if state["sketch_ref"] != str(source):
            raise ValueError("请选择本工具生成的原目录中的项目")
        original = state["revisions"][state["current_revision"]]
        if json.loads(source.read_text(encoding="utf8")) != original:
            raise ValueError("输入记录已改变，请用选项 3 重新求解")
        if path.name == "review.json" and (folder / "delivery").exists():
            raise ValueError("本次已出图，修正时请用选项 5 打开 delivery 下的 project.json")
        if mode == "5":
            for row in original.get("measurement_records", original.get("measurements", [])):
                print(row["id"], row.get("from"), "→", row.get("to"), row.get("value_mm"), "mm")
            identifier = input("输入要修正的测量编号：").strip()
            value = measurement(input("新的实测值（毫米）："))
            state = change_measurement(state, identifier, "correct", value_mm=value)
            project = state["revisions"][state["current_revision"]]
    elif mode in ("1", "2", "3", "6", "7", "8"):
        project = collect(mode)
    else:
        raise ValueError("请使用菜单中的编号")

    if mode != "4":
        root = root.resolve()
        root.mkdir(parents=True, exist_ok=True)
        folder = Path(mkdtemp(dir=root, prefix=datetime.now().strftime("%Y%m%d-%H%M%S-")))
        source = folder / "input.json"
        source.write_text(json.dumps(project, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf8")
        print("本次目录", folder)
        if mode == "5":
            state["sketch_ref"] = str(source)
        else:
            state = new_state(project, sketch_ref=str(source))
        state = solve_current(state)
        save(folder / "review.json", state)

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
