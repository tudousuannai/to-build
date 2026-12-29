# Survey Solver V1.0

量房几何求解器。以 [#72](https://github.com/tudousuannai/to-build/issues/72) 为规格基线。T01 独立入口用于求解一间双线正交矩形房间，可在 Windows 或其他支持 Python 3.10+ 的系统本地运行。

在仓库根目录运行以下命令。输入和报告采用 UTF-8 JSON。

~~~powershell
python -m survey_solver examples/rectangle.json
python -m unittest discover -s tests -v
~~~

## Windows 本地试用

双击 Start.cmd，按数字后回车。首次试用可选 2 查看带洞口的阶梯房。运行环境为 Python 3.10+ 和 ezdxf 1.4.3。本机试用目录复用相邻 survey-solver 的运行环境。其他电脑可在项目根目录执行 py -m venv .venv 再执行 .venv\Scripts\python.exe -m pip install -r requirements-dxf.txt 安装依赖。

1. 矩形房间按毫米依次输入东西净宽、南北净深、南墙厚、东墙厚、北墙厚、西墙厚。西南内角为原点，东为 X 正向，北为 Y 正向。
2. 阶梯房演示使用合成数据。
3. 导入现有量房 JSON，结构参考 examples。此入口使用量房输入文件，AutoCAD 原图采集另见 cad/README.md。
4. 继续复核时选择原目录中的 review.json。保留原目录和 input.json，重新打开会生成新的预览。

5. 修正尺寸时打开尚未出图的 review.json 或已出图的 delivery/project.json。输入测量编号和新的毫米值，在新目录中重新复核。每次修正一条，多次修正可依次选择最新目录中的 review.json。

6. 阶梯房实测。适用于室内矩形、南墙内侧齐平、外侧分两段墙厚且东段有一个洞口的房间。西南内角为原点，向东为正，分界位置 M2 锁定。洞深随东段墙厚。按提示输入现场读数，缺少独立实测的外总宽 M5 可直接回车。此模板沿用阶梯房示例的关闭美化设置。

7. 双房共墙。西、东两间并排，南北内墙面齐平。按顺序录入西房净宽、中隔墙厚、东房净宽、西外墙厚、东外墙厚、共同净深、南外墙厚、北外墙厚。M9 为东西外墙内面间的总跨，包含中隔墙，未独立实测可按回车跳过。
8. 三房 T 形隔墙。西侧一间通长，东侧分南北两间。按顺序录入西房净宽、南北向隔墙厚、东西总跨、西外墙厚、东外墙厚、东南房净深、东西向隔墙厚、南北总跨、南外墙厚、北外墙厚。锁定 M3 和 M8，均量至外墙内面，含中间隔墙。

两种模板均以西南内角为原点，适用矩形外轮廓，关闭美化，不含门窗洞口。每项单位为 mm。

每次新建均写入 jobs 下的独立目录。对照控制台实测值与候选值，在 CAD 中打开 preview.dxf 核对。回车暂停，输入 YES 并回车确认。delivery 中的 drawing.dxf 为可编辑独立图纸，project.json 保存确认与历史，report.json 记录候选和调整。出图后需要修订时请用选项 5。此入口以输入副本作为项目来源，输出独立 DXF，不会写回原 DWG。

## T01 输入契约

| 字段 | 内容 |
| --- | --- |
| units | 必须为 mm |
| datum | 边界参考点的编号与明确的 x、y 毫米坐标 |
| rectangle.inner / rectangle.outer | 各有四个不同的 P 编号，均按西南、东南、东北、西北排序，分别定义两道闭合轮廓 |
| rectangle.walls | 按南、东、北、西排序的四个 W 编号 |
| measurements | 每条记录有唯一 M 编号、axis（x 或 y）、from / to 参考点编号、正数 value_mm 和 kind（clear 或 thickness） |
| sketch | 可选原草图参考信息，尺寸求解只使用确认的拓扑、基准和实测记录 |

测量引用的是实际测量的墙面。按轴方向由小坐标一侧到大坐标一侧输入。例如 P1（内西南）到 P2（内东南）的 X 向读数表示内净宽。所有输入观测均按独立记录保留。

## T01 输出契约

- 成功退出码为 0，状态为 candidate。points 按 P 编号返回 [x, y]。walls 按 W 编号返回分别引用两个边界顶点的 inner 和 outer 及 thickness_mm。报告包含原始测量、candidate_mm 和带符号的 residual_mm。坐标系统与 datum 一起返回。
- 无效、缺失或相互矛盾的输入以退出码 2 返回 invalid，并在 diagnostics 中提供原因。
- T01 的 formal_output_allowed 恒为 false。此阶段验收范围为闭合几何和测量报告。

测试通过公开命令行入口读取合成 JSON、核对几何和诊断。样本中的草图与实测比例故意不一致。

## T02/T03 平差与锁定

每条测量可指定 confidence 为 high、normal、low 或 locked，省略时使用 normal。前三种的初始权重分别为 4、1、0.25。可用 config.weights 单独覆盖大于零的权重，这些参数等待样本校准。锁定测量和确认的拓扑、基准采用精确等式。一致的软约束及矛盾的重复观测均保留，报告同时附带原始记录与实际权重。

平差最小化所有软观测的加权残差平方和。报告返回 weighted_sse_mm2、original source（source 字段）、带符号残差和 absolute_residual_mm。残差绝对值 0–30 mm 为 normal，超过 30 但小于 100 mm 为 medium，100 mm 及以上为 severe。此检查点仅允许 normal 项进入 review_ready 状态，且仍需人工确认。

锁定冲突返回 infeasible、退出码 2 及涉及的观测编号。若十进制输入超过可往返的 JSON 数字精度，入口明确报错，避免把两个不同的锁定值悄悄解析成相同数。

## T04–T06 审查、缺测和复杂户型

config.thresholds_mm 可配置 normal_max 和 severe_min，默认分别为 30 和 100。对中等残差，comparison 记录保留实测值与允许调整时的加权误差平方和，并列出调整后新增的严重残差编号。只有两案有效、整体误差下降且没有新增严重项时，该项才可进入确认。严重或无法有效比较的记录交由人工处理。

欠约束返回 underdetermined、退出码 2。无法定位的轴坐标为 null，已确定的坐标和相对距离保留。needed_measurements 提供补测参考点和投影方向。需要复核点先后顺序的建议标记 order_confirmation_required。

用 layout 替代 rectangle 可提交复杂正交户型。layout.walls 中每面墙由 W 编号、inner 和 outer 两条有序 P 编号链、direction（horizontal 或 vertical）及 outer_side（negative 或 positive）组成。两道墙面各至少有两个点。T 形连接需在被接入的墙面上列出同一接点编号。layout.rooms 使用 R 编号和逆时针 boundary 点链表示预期闭合空间。所有边由连续确认面组成，尾点直接闭合到首点。可通过 config.wall_thickness_mm 的 min、max 设置待校准的厚度范围。

核心核查墙面、墙带及房间的交叉、重叠、未闭合边、零长度及未声明的封闭空间。几何错误返回 invalid_geometry、退出码 2，诊断给出相关编号。可接受的测量类型包括净距 clear、厚度 thickness、跨段总长 span 和位置偏移 offset。

## T07 墙面基准和可变厚度

一面墙的一对确认墙面对应一个厚度。连续墙可由多个 W 对象组成，分别保留实测厚度。layout.continuations 可确认两段之间的横截面。每条声明包含两个 walls 编号、共同的 inner_join 和按墙编号顺序提供的 outer_ends。三点的沿墙坐标由已确认横截面严格对齐。报告的 connections 保留原始连接编号并以 step 标记外侧台阶。

在 layout 输入中，thickness 测量必须沿同一面墙的法线，引用该墙的两道墙面。报告的 reference_faces 逐端记录引用的 W 编号和 inner 或 outer 墙面。净距和跨段总长继续使用各自明确的参考点。

## T08 门窗矩形

layout.openings 由 O 编号、所属 wall 和按西南、东南、东北、西北排列的四个独立 corners 构成。depth_mode 默认 wall，洞口进深跟随两道墙面。设为 independent 时，用 anchor_face 固定 inner 或 outer 参考面，并用实测约束进深。使用 opening_width 录入沿墙宽度，opening_depth 录入法向进深，offset 录入墙角到洞口边的定位尺寸。

输出 openings 保留稳定编号、所属墙、角点、实际宽度和进深。校核矩形的可用墙段范围及相互重叠。正式图层、填充和墙线表达仍等待授权样图。

## T09 尺寸偏好

对可进入确认的基础候选，默认尝试 80、120、240、280、300 mm 常用墙厚，再尝试尺寸尾数 0 或 5。同一目标采用满足全部条件的较小加权误差方案。把每个偏好作为临时等式重新全局求解，持续核对锁定、几何、分级和中等残差。相对最初基础解，单条绝对残差与整体加权残差均方根最多各增加 5 mm，任何测量的告警等级不得升高。

config.preferences 支持 enabled、wall_thicknesses_mm 和 budget_mm。初始预算 5 mm 可收紧。参数等待授权样本校准。结果的 baseline 保留美化前的几何、测量与目标。beautification 记录采用的变化，最终测量记录保留各条原始读数。
