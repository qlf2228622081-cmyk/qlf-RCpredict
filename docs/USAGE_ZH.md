# 使用指引：真实 N1 → 版图后稳定性预测 → DE

## 1. 接入前确认什么

本流程面向已经具有 AnalogFlow 生产环境的使用者。先从 README 完成 CPU/GPU 验收。
固定电路、PDK、测量定义、版图配方、TabPFN 3.5 checkpoint、上下文与规格合同。
模型只接收 sizing 和真实同候选 N1-TT8，不读取新候选的真实后仿结果来回填预测。

适用的模型输出为五个标准 RC PVT 下的 PM、GM、s_m、m_t。其他性能项仍来自
接收端的 N1；其测角轴逐电路记录在 `assets/manifest.json` 的 `n1_pvt`。
不要把代理五角轴直接替换成 N1 非稳定性评分角轴。

## 2. 首先把尺寸送进真实 N1

使用接收端 DE 的原始参数框和离散网格：

```python
import sys
sys.path.insert(0, "/absolute/path/to/skills/analogflow-standard5-tabpfn")
from runtime import api

p1 = api.project_p1(circuit, candidate_sizing, original_search_box, original_steps)
if p1["accepted"]:
    sizing_for_n1 = p1["vars"]
    # 接收端在这里调用自己的真实 N1 job，并保存实际使用的 vars.spice。
else:
    # 记录此槽拒绝；保留原始预算和失败处理，不随机重抽额外候选。
    pass
```

这些变量来自你的 DE，不是本文提供的假数据。P1 helper 只检查已锁定的最小宽度与网格，
不证明完整布局、走线、DRC 或 LVS 合法。

N1 完成后应有：

- 候选提出的完整 sizing（包括实际 Ib）。
- 该 N1 job 实际使用的 `vars.spice`。
- 同一个 job 的完整 `judge_result.json`。

N1 的 `exam_ok`、测量有效标记、TT8 和要求的角轴均需通过接口检查。
原理图某些非 TT 规格失败可正常进入评分；非有限的 settling 等诊断值会保留失败语义。
TT8 非有限、测量无效或 TT PM 非正的输入会被拒绝。

## 3. 导出单个真实候选

先设置 `$SKILL_DIR` 和匹配的 Python 环境，随后执行 README 中的 `export_n1.py` 命令。
工具输出：

```text
{
  "circuit": "NMCNR",
  "generation": 0,
  "candidates": [{
    "candidate_id": "e000",
    "sizing": <完整候选参数>,
    "n1_sizing": <从实际 N1 vars 文件读取的参数>,
    "n1_report": <实际同 job 的完整 judge 报告>,
    "n1_vars_sha256": <自动计算的文件身份>
  }]
}
```

这是结构说明。实际数字全部由工具从你的 job 读取。

候选参数 JSON 直接采用 `{参数名: 数值}`。`vars.spice` 采用每行一个 `.param NAME=数字`，
允许十进制/科学计数法和整行注释，不解析表达式或单位后缀。请由原 N1 执行环境先导出已求值数字，
不要猜测单位换算。W/L 为 µm、MOS 倍数为计数、`I_Ib` 为 A；TT8 单位及变换见
skill 的 `references/method.md`。

工具从两份来源独立读取 sizing 并逐项比较。不要把期望 sizing 简单复制成 `n1_sizing`
来绕过真实 job 核对。校验失败时不会生成新的有效输入。

## 4. 多候选批处理

接收端可直接调用导出函数，在同一代组装候选列表：

```python
import sys
from pathlib import Path

skill = Path("/absolute/path/to/skills/analogflow-standard5-tabpfn")
sys.path.insert(0, str(skill))
sys.path.insert(0, str(skill / "scripts"))
from runtime import api
from export_n1 import export_candidate

candidates = []
for job in completed_valid_n1_jobs:
    one = export_candidate(circuit, job.candidate_id, job.sizing_path,
                           job.actual_vars_path, job.judge_result_path, generation)
    candidates.extend(one["candidates"])

batch = {"circuit": circuit, "generation": generation, "candidates": candidates}
api.write(work_dir / "n1.json", batch)
request = api.prepare_request(circuit, candidates, generation)
api.write(work_dir / "request.json", request)
response = api.predict(work_dir / "request.json", work_dir / "response.json")
scores = api.score_response(request, response,
                           {c["candidate_id"]: c["n1_report"] for c in candidates})
api.write(work_dir / "scores.json", scores)
```

`completed_valid_n1_jobs`、`work_dir`、`circuit`、`generation` 来自真实接收端调度。
仅将通过 N1 质量检查的候选加入推理批次；不合格槽必须由控制器保留并计入既定预算。
整批没有可用候选时记录无有效输入，不调用空批次。

## 5. 如何把预测分数回灌 DE

`scores["scores"]` 中每行对应一个 `candidate_id`，含 `fitness`：

```text
[失败项数, round(归一化总缺口, 6), -最低相对裕量]
```

按字典序最小化：先比较失败项数，再比较缺口，前两项相同再比较裕量。
这里的“失败项”按指标最差角统计，不是失败角数。

- PM/GM/s_m/m_t 由带方向性误差修正的标准五角代理判定。
- 其余项目按原 N1 及冻结规格判定。
- 下限约束使用 `预测值 - 下侧误差修正量`，上限使用 `预测值 + 上侧误差修正量`。
- 已可行个体仍按最低相对裕量区分，避免全部落在 `[0,0]` 平局层。

将同一 evaluator 下得到的父代与试验个体 fitness 交给原有 DE 比较与 tie policy。
不要将旧 N1-only 分数和新 Strategy B 分数直接混比，也不要只取每一代的最优个体来替代 DE。
请求、响应和分数中的身份字段由代码自动生成，使用者无需手填哈希。

## 6. 异常怎样处理

接口会拒绝：完整尺寸缺失、同 job 尺寸不一致、无效 TT8、缺角、代理非有限值、
响应重复/漏候选、响应身份不匹配、上下文 geometry 重合、错误权重等。

接收端控制器应按现有政策记录 invalid slot 或停止失败的 evaluator 批次；
不得将缺失预测补成零、只用 TT 冒充五角、静默改用另一个模型或计为规格通过。
如果 PDK、版图配方、目标定义或电路发生变化，旧校准数据不能直接证明新域准确度。

## 7. 选中之后的物理流程

完整 sizing 锁定后，由接收端实际 `controller.chain` 记录方案并推进物理阶段。
通过 DRC/LVS、有效同源 PEX 后，先测标准 RC 五 PVT。物理失败、测量无效和规格失败都要保留。
本 skill 不调用 EDA、不修改默认生产插件、不提供新终点的真实后仿通过证明。
额外 RC 专题不在此交付范围内。

## 8. 验收怎么判定

1. `verify --assets-only`：随包资产清单、四电路及 4,000 行上下文检查通过。
2. CPU tests 与 `replay-scores`：错误输入拒绝、真实 N1 导出和归档评分复现通过。
3. `verify`：你的外部本地 checkpoint 内容指纹正确。
4. `acceptance.py --gpu --circuit ...`：在记录的环境中预测及分数落在预设数值容差内，分类与排序一致。
5. 接收端若做新物理验证，应独立记录其真实结果，不能用上面的模型回放替代。

原 GPU 验收每电路八候选 × 五角 × 四指标；该样例一致性结果不等于新设计的准确度保证。
详细界定与文件身份见 skill 的 `references/acceptance.json`。
