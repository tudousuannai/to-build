# 室内设计自动化｜四项目开发入口

[#72](https://github.com/tudousuannai/to-build/issues/72) · [#93](https://github.com/tudousuannai/to-build/issues/93) · [#104](https://github.com/tudousuannai/to-build/issues/104) · [#126](https://github.com/tudousuannai/to-build/issues/126) · [#147](https://github.com/tudousuannai/to-build/issues/147)

## 现行量房规格与调度 · 2026-12-31

[#72](https://github.com/tudousuannai/to-build/issues/72) · [统一路线图与任务台账](https://github.com/tudousuannai/to-build/blob/main/docs/INTERIOR-AUTOMATION-ROADMAP.md)

**目标与基线** 从真实读数经拓扑、求解、异常定位及人审到独立 CAD 与公司规范。survey/t12-integration 的 0343a66 已有求解、回退及 DXF，138 项为历史回归；矩形有试用反馈，阶梯、共墙双房及 T 形三房需现场验证。转换对照不能替代原始读数。

**顺序** P0 #153 保护试用入口、外部依赖及验收基准。P1 #76 复核误差边界，与 #84 拓扑减步、#85 快录和 #89 独立交付准备并行。#86–88 对齐候选、确认、报告及修改失效；#90 解耦试用包并实测 2018 和实际部署版本断网恢复，#91 用授权开发样本适配公司规则。两项通过后 #92 用未调参住宅验收。先测录入时间，成为主要瓶颈再提升手绘或照片辅助；不要求全自动手稿或任意异形。

**现行误差规格** |偏差| ≤30 mm 可按规则自动调整；>30 且 ≤100 mm（含恰好 100）仅在满足约束、整体加权误差下降且不引入其他严重冲突时调整，无法有效比较转人工；>100 mm 必须人工判断。锁定尺寸不得静默修改。墙厚优先 80/120/240/280/300 mm，个位优先 0/5，服从约束与误差。 这项新决策替代旧版 ≥100 定义。solver.py 和 preferences.py 的旧边界尚待 #76 修改及正负边界回归，期间恰好 100 仍人工处理。求解规则不跨产品移植。

**放行** 比较同范围人工原始结构图与工具总时，分记粗绘、录入、求解、异常人工改正、CAD 完善、漏错与误调。工具全程须更快，硬约束、完整性、原件保护、真实标注、当前版本人工签认均通过。#91 与 #131 共用客观观察；#89 提供交付反例，不等待施工图。

同范围登记纯人工与工具全流程用时、人工返工、自动执行、AI 介入次数、可得的真实 Token、断网或无 AI 时可完成步骤/总步骤、错误发现与恢复。缺失填未测。常规计算本地化，规则和脚本复用，输入、配置、代码、资产或环境变化要使相关缓存与确认失效。AI 仅辅助陌生样本和异常，保留人审。

> 以下保留原始检查点操作说明，描述旧版行为。冲突的业务范围、规则、优先级及依赖由上文和关联票现行段取代，其他验收条件保留。本轮未修改运行程序。

---

# Survey Solver V1.0

量房几何求解器。以 [#72](https://github.com/tudousuannai/to-build/issues/72) 为规格基线。T01 独立入口用于求解一间双线正交矩形房间，可在 Windows 或其他支持 Python 3.10+ 的系统本地运行。

在仓库根目录运行以下命令。输入和报告采用 UTF-8 JSON。

~~~powershell
python -m survey_solver examples/rectangle.json
python -m unittest discover -s tests -v
~~~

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
