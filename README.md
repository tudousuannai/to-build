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
