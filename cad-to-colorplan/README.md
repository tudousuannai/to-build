# CAD-to-ColorPlan 像素原型

基于 to-build 1f0d95b 的 docs/CAD-to-ColorPlan-SPEC.md 和 #93 最新批次。仅用于本地验证。真实图纸、配置、素材、输出放在已忽略的 local/ 内，不提交。

## 运行

Windows，Python 3.12.10，依赖见 requirements.txt。标准 Python 环境下在本目录运行以下命令。示例请使用新目录，测试灰度渐变仅检查坐标。

    python -m pip install -r requirements.txt
    python -m unittest -v test_colorplan
    python -c "import json,pathlib,test_colorplan as t; p=pathlib.Path('local/demo'); p.mkdir(parents=True); (p/'job.json').write_text(json.dumps(t.fixture(p)),encoding='utf8')"
    python colorplan.py local/demo/job.json --debug

本机内嵌 Python 的 ._pth 禁用了当前目录，实际测试命令如下。

    ../../.floorplan-tools/python/python.exe -c "import sys;sys.path.insert(0,'.');import unittest;unittest.main(module='test_colorplan',verbosity=2)"

## #94–99 最小接口

示例见 test_colorplan.fixture。source 只提供 DWG 文件名，程序不打开原件。各层 mapping 必须与总 mapping 一致，含 window（毫米范围 xmin ymin xmax ymax）、size（宽高像素）、origin（左上像素对应 CAD 坐标）、axes（right-down）、pixel_mm（毫米/像素）。仅比较声明和实际尺寸，无法发现错误声明下的图内偏移。

lines 为不透明白底线稿。wall、cabinet、exclude（家具和非地面）、boundary（虚拟分界）为黑底白前景二值 PNG。元素轮廓由输入提供。seeds.floor、seeds.bath 和可选的 seeds.kitchen 为左上原点像素点数组，每个需填充的连通域至少一点。厨房与卫生间共用 style.bath 和 bath.png，开放式厨房需标明与普通地面的分界。审查标记也支持可选 kitchen 多边形。未标记区域留白，尚不能判断漏标。close_px 默认关闭，仅在内部闭合屏障。虚拟分界像素按邻近区域归属回填。纹理按统一左上角和 pixel_mm 裁切。style 内两类纹理、墙柜色、阴影偏移和模糊（输入像素）、透明度、颜色及输出 margin（每侧像素）由调用方提供。long_edge 默认 4000，quality 默认 95。

退出 0 表示输入处理成功，2 表示局部跳过，1 表示失败。JPG 发布到任务目录，重名拒绝。--debug 新建独立目录保留输入图、分类遮罩、无损预览和 JSON 报告。

## 2026-12-28 开发证据与待验项

- #94/#95 默认配置初始化失败。在独立空目录放置 probe.scr 后执行以下命令。仅使用空白图，不指定用户 DWG。

      & 'F:\AutoCAD 2024\accoreconsole.exe' /isolate ColorPlanProbe "$PWD\profile" /s "$PWD\probe.scr" *> isolated.log

  合成矩形 PNGOUT 得 942×534 RGB，白线 2810 像素，背景 RGB(33,40,48)。仅证实原生出图可行。下一步验证固定窗口、白底打印样式、图层切换前后对齐和源文件保护。暂不增加矢量引擎。
- 共享台账 S01 对应量房手稿，未确认配对人工彩平。桌面与下载目录未找到指定参考图。#131 图层、块和打印样式待授权样本核对。量房本地 main 99ca235 的 survey_solver/cad_bridge.py 为求解预览任务接口，未移植。#83/#84/#127 选区及保护接口、使用许可仍待核验。
- #96 未确认视觉值。#97–99 合成测试覆盖对齐、连通冲突、外部点位、纹理不足、家具空隙、墙影、柜内线稿、尺寸与重名。未验证真实 DWG 到 JPG、独立五套样本、耗时、公司版本与离线部署。#102 界面等待 #101。

### #95 复测与 #97–99 集成（合成 DWG）

在本目录用 PowerShell 运行。probe.ps1 仅在新建目录创建合成图，reprobe.ps1 只打开该图的副本，前后比对源文件 SHA-256。两次调用各用独立数据目录，隔离注册表名称相同，请顺序执行。脚本为开发取证保留 local 下的临时图、日志和配置。

    $dir = .\probe.ps1
    $repeat = .\reprobe.ps1 (Split-Path $dir -Leaf)
    ../../.floorplan-tools/python/python.exe verify_probe.py $repeat

registered.scr 在同一固定视窗按图层选择五组实体。verify_probe.py 核对两端定位框和线稿上的轮廓，移除定位框，填闭合轮廓，生成示例配置后调用渲染器，检查家具、空隙、墙柜、门洞和地面。脚本只认识该测试图的单位、图层、点位和背景，测试渐变不可用于业务出图。

AutoCAD 2024 实测原件哈希未变。五图各 942×534，定位框一致。建图当次和重新打开副本相比，墙、柜、分界完全一致，线稿与家具层各有 242 个像素变化，集中在 x=470/471 的同一家具边。两轮内的轮廓均对齐。禁止跨次混搭导出。4000 px 是 JPG 输出尺寸，原生采样精度尚未达到该尺寸。尚未验证 CTB/STB、实际框选、真实公司图层或用户未保存会话。

### #95 高清固定窗口复测（合成图，AutoCAD 2024 中文版）

优先使用此路径验证高清输出。沿用上方 probe.ps1 创建的合成图目录。两次打开不同副本，均按同一个窗口打印，未修改源文件。仅适用于此测试图。

    $id = Split-Path $dir -Leaf
    $first = .\reprobe.ps1 -HighResolution -Probe $id
    $second = .\reprobe.ps1 -HighResolution -Probe $id
    ../../.floorplan-tools/python/python.exe verify_probe.py $second --compare $first

hd.scr 使用 PublishToWeb PNG.pc3 的 5K 画幅，按层开关、固定窗口、居中打印。脚本内两个 chr 拼出中文驱动单位“像素”。未使用公司打印样式或线宽。核验程序检查五张 5120×2880 图片、定位框、裁后宽度及跨轮二值轮廓，尺寸不足或对比不一致即停止。

两轮定位框内均为 4190×2620，五层二值图差异均为 0。另以 Pillow 对比整幅 RGB 也完全一致。原件 SHA-256 未变。合成测试 JPG 为 4000×2561（含每侧 80 px 留白）。旧 PNGOUT 路线仍可复现低分辨率差异。两次重开副本的对比与建图当次对比重开副本条件不同，不能据此认定偏移根因已排除。

### 实图分区检查

    python review_masks.py local/example local/example/marks.json
    python -m unittest test_colorplan test_review_masks

仅在已确认窗口内全部可见 HATCH 为墙体时使用。输入同窗口白底 plan.png 和 wall.png（仅墙体填充）。检查尺寸及每个填充像素在完整线稿中是否存在，不能识别缺失的墙或错误分类。标记 JSON 示例见 test_review_masks.py，viewport 为线稿去白边后的参考宽高，inside、bath、cabinet、exclude 均为多边形列表，每个多边形按 x,y 交替排列。swatches 仅作分类检查。输出独立目录，保留二值遮罩和诊断图，不替代正式渲染。未经确认的样本标记和导出脚本保留在 local/。

### 复核遮罩后试渲染

    python proof.py local/example/review-xxx local/example/style.json

复用 review_masks.py 的输出及上一级 plan.png。配置沿用 wall、cabinet、shadow、floor.file、bath.file。两个素材必须按线稿裁切尺寸预先配准，试渲染不拉伸。shadow.continuous 为 true 时沿 offset 的方向连续生成墙影，留出投影边距后合成。每次新建目录，报告固定为 partial，标明使用了人工区域。此入口供案例复核，原始纹理及取样坐标仅在本地保留。

### CAD 预检与技能审查

在项目目录执行以下命令。输出文件必须为新路径，真实数据请放在 local 下。

    python cad_check.py local/current.dxf local/audit.json --profile local/profile.json --baseline local/previous.dxf

两个可选参数分别检查项目选区及家具、对照旧版模型空间。输出包含图层分类计数、块参照、圆和填充的句柄与近似包围盒、房间文字及纹理候选。候选不直接改变遮罩。对比只覆盖上述对象的记录字段，不能证明几何或图纸完全相同。不要按坐标合并重叠对象。DWG 全量模式在隔离副本上先 DXFOUT，在家具导出之前检查结果。--debug 保留 audit.json。快速模式继续校验源图和 PNG 摘要，不重做 DXF 盘点。

审查范围为上游 SKILL.md 及选定源码，项目独立实现，未安装或执行第三方 Skill。

- [CAD Edit](https://github.com/xy425yi/claude-cad-skill/tree/main/skills/cad-edit) 的 scripts/core.py 提供控制台编排参考。仓库 MIT。排除 TrueView，沿用副本隔离及超时，不使用其关闭 SECURELOAD 的脚本。
- [CAD Drawings](https://github.com/numikel/cad-drawings/tree/main/skills/cad-drawings) 的 scripts/cad.py、cadlib/qa.py 和 dxf.py 提供检查和版本比较参考。仓库 MIT。保留本机控制台工作流，不启用 COM 或写图操作。
- [DXF Design Data](https://github.com/dewalt-1/dxf-design-data) 的 scripts/extract_dxf.py 提供结构化提取参考。检查时未找到根目录 LICENSE，未移植源码。按照住宅图纸使用毫米和中文标签，未引入工业柱网假设。

### 双墙色与厨卫分区

复核配置的 partition 多边形记录普通墙，按已确认墙线标注，须避开门窗洞口。wall 为已核对的实填墙，重叠时实填墙优先。两类墙的投影覆盖地面和柜体底色，线稿置顶。淋浴区纳入 bath，勿列入 exclude。颜色分别由 style 和审查 swatches 的 wall、partition 设置。图例分类仅用于彩平表现。

### 台面与池体

厨房、洗衣房台面和冰箱位在标记配置 unpainted 中按多边形留白。basins 每项为 [[x,y],[左,上,右,下]]，均为 viewport 坐标。选择台盆、水槽或浴缸内部白底点，检查框须覆盖池沿。按原图闭合轮廓填充，触框则中止。蓝色由 swatches.water 和 style.water 配置，试稿采用 #A8D9EF。龙头、排水口及原有线稿保留。
