# qlf-RCpredict

**面向 AnalogFlow 的版图后稳定性预测与 DE 反馈 Skill。**

输入完整电路尺寸和同一候选的真实原理图 TT 八指标，使用固定 TabPFN 3.5
及各电路上下文，预测 **Standard-RC × 五 PVT** 的版图后 PM、GM、s_m、m_t，
再按方向性误差修正和 Strategy B 规则输出 DE 选择分数。

本仓库提供可安装的 skill、推理/打分代码、四电路上下文、规格及校准参数、
归档回放样例和迁移验收记录。[Release](https://github.com/qlf2228622081-cmyk/qlf-RCpredict/releases/tag/v1.0.0-standard5)
提供轻量 skill 包和单独的固定模型权重包。运行时读取本地权重，不自动下载或升级。

## 1. 支持范围

| 电路 | 接口名称 | 上下文独立设计 | Standard-RC 行数 |
|---|---|---:|---:|
| NMCNR | `NMCNR` / `amp_nmcnr` | 200 | 1,000 |
| SMCNR | `SMCNR` / `amp_smcnr` | 200 | 1,000 |
| Cascode | `Cascode` / `amp_cascode_miller` | 200 | 1,000 |
| TCFC | `TCFC` / `amp_tcfc` | 200 | 1,000 |

- **输入**：完整 sizing + 真实同候选 N1-TT8：gain、GBW、PM、GM、power、PSRR−、SR、settling。
- **输出**：每候选 5 角 × 4 稳定性指标，以及 `[失败项数, 归一化缺口, -最小相对裕量]`。
- **固定模型**：`tabpfn-v3.5-20260909.safetensors`；TabPFN Python 包版本 `10.0.0`。
- **使用条件**：已有匹配的 AnalogFlow 电路、PDK、测量定义和版图配方。源码不附 PDK 或 EDA 工具。
- **结果边界**：代理分数用于选型；最终完整 sizing 仍须进入真实 DRC/LVS、PEX 和 POST 流程。

五个代理 PVT 固定为：`tt_1p80V_27C`、`fs_1p98V_125C`、`ss_1p62V_m25C`、
`ff_1p98V_m25C`、`sf_1p62V_125C`。N1 非稳定性评分沿用各电路归档的原理图角轴，
具体见 `assets/manifest.json`；Cascode 的原理图轴有六角。模型上下文仅含标准 RC 五角。

## 2. 文件位置

```text
qlf-RCpredict/
├── README.md
├── LICENSES.md
├── docs/USAGE_ZH.md
└── skills/analogflow-standard5-tabpfn/
    ├── SKILL.md                  # 给接收端 Agent 的工作指引
    ├── scripts/                 # 导出 N1、校验、预测、打分、验收
    ├── runtime/                 # 可移植推理及原始评分计算
    ├── assets/                  # 四电路上下文、校准、规格、归档样例
    ├── references/              # 方法、接线、许可和实测验收记录
    ├── tests/                   # CPU 接口与错误输入检查
    └── SHA256SUMS               # 随包文件校验清单
```

模型权重单独放在 Release，普通 `git clone` 保持轻量。GitHub 普通 Git 文件有
100 MiB 限制，Release 单文件上限为 2 GiB，适合这里的固定权重包。
[GitHub 官方说明](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github)。

## 3. 先做 CPU 验收：无需权重、GPU 或 AnalogFlow

以下命令在 Bash/WSL/Linux 中执行：

```bash
git clone https://github.com/qlf2228622081-cmyk/qlf-RCpredict.git
cd qlf-RCpredict
python3 -m venv .venv-check
source .venv-check/bin/activate
python -m pip install numpy==2.4.6 PyYAML==6.0.3

export SKILL_DIR="$PWD/skills/analogflow-standard5-tabpfn"
python "$SKILL_DIR/scripts/standard5.py" verify --assets-only
python -m unittest discover -s "$SKILL_DIR/tests" -v
python -m unittest discover -s tools/tests -v
python "$SKILL_DIR/scripts/standard5.py" replay-scores
```

`verify --assets-only` 会明确显示 checkpoint 未检查。`replay-scores` 使用归档预测值
重算四电路各八个候选的 Strategy B 分数，不会运行新的模型推理或仿真。

## 4. 配置固定本地权重

### 已有自己的权重

在匹配的 GPU Python 环境中设置：

```bash
export SKILL_DIR="$PWD/skills/analogflow-standard5-tabpfn"
export ANALOGFLOW_TABPFN_MODEL_PATH='/absolute/path/to/tabpfn-v3.5-20260909.safetensors'
python "$SKILL_DIR/scripts/standard5.py" verify
```

也可以给 `verify` / `predict` / `acceptance.py` 传 `--model-path`，其优先于环境变量。
文件可以保留在 skill 目录外。程序自动核对已锁定的内容指纹；缺失或不匹配会在模型加载前报错。

### 从本项目 Release 获取同一固定权重

先阅读 [模型原始许可](skills/analogflow-standard5-tabpfn/licenses/TABPFN-3.5-LICENSE.txt)。
公开下载的模型依其原始非商业许可分发；已有独立授权者按自己的适用协议使用。
本项目不向其他用户转授仓库所有者的个人授权。

权重压缩包约 778 MiB，以五个分片发布，便于并行传输。下载到同一目录：

- [part001](https://github.com/qlf2228622081-cmyk/qlf-RCpredict/releases/download/v1.0.0-standard5/tabpfn-v3.5-20260909-local-weights.tar.gz.part001)、[part002](https://github.com/qlf2228622081-cmyk/qlf-RCpredict/releases/download/v1.0.0-standard5/tabpfn-v3.5-20260909-local-weights.tar.gz.part002)、[part003](https://github.com/qlf2228622081-cmyk/qlf-RCpredict/releases/download/v1.0.0-standard5/tabpfn-v3.5-20260909-local-weights.tar.gz.part003)、[part004](https://github.com/qlf2228622081-cmyk/qlf-RCpredict/releases/download/v1.0.0-standard5/tabpfn-v3.5-20260909-local-weights.tar.gz.part004)、[part005](https://github.com/qlf2228622081-cmyk/qlf-RCpredict/releases/download/v1.0.0-standard5/tabpfn-v3.5-20260909-local-weights.tar.gz.part005)
- [分片清单 MODEL_PARTS.json](https://github.com/qlf2228622081-cmyk/qlf-RCpredict/releases/download/v1.0.0-standard5/MODEL_PARTS.json)
- [完整权重包 SHA256](https://github.com/qlf2228622081-cmyk/qlf-RCpredict/releases/download/v1.0.0-standard5/tabpfn-v3.5-20260909-local-weights.tar.gz.sha256)

先将实际下载目录记为 `MODEL_DIR`；通过网页下载的使用者也需要设置：

```bash
export MODEL_DIR='/absolute/path/to/weights-download'
```

已安装并登录 GitHub CLI 的使用者，也可在仓库根目录一次下载全部分片：

```bash
gh release download v1.0.0-standard5 --repo qlf2228622081-cmyk/qlf-RCpredict \
  --pattern 'tabpfn-v3.5-20260909-local-weights.tar.gz.part*' \
  --pattern 'MODEL_PARTS.json' \
  --pattern 'tabpfn-v3.5-20260909-local-weights.tar.gz.sha256' \
  --dir "$MODEL_DIR"
```

在仓库根目录运行合并工具；它逐片和整体校验，任何缺失或损坏都会报错，并保留已有的不同内容文件。
合并成功后再解压：

```bash
python tools/assemble_weights.py --parts-dir "$MODEL_DIR"
cd "$MODEL_DIR"
sha256sum -c tabpfn-v3.5-20260909-local-weights.tar.gz.sha256
tar -xzf tabpfn-v3.5-20260909-local-weights.tar.gz
cd tabpfn-v3.5-20260909
sha256sum -c SHA256SUMS
export ANALOGFLOW_TABPFN_MODEL_PATH="$PWD/tabpfn-v3.5-20260909.safetensors"
```

权重包内同时含原始许可、NOTICE 和模型身份说明。SHA256 用于核对文件，不参与预测精度计算；
使用者无需填写逐候选哈希。模型内容指纹固定为：

```text
ece4d67eadfea42eb0e610df5189bea60cb7f31073d81e9c7a019b76eacf0be3
```

### GPU 环境

| 电路 | Python | PyTorch / CUDA 构建 | TabPFN |
|---|---|---|---|
| NMCNR / SMCNR / Cascode | 3.11.18 | 2.7.1+cu126 | 10.0.0 |
| TCFC | 3.12.13 | 2.10.0+cu128 | 10.0.0 |

详细包版本见 skill 中的 `requirements-three-circuit.txt`、`requirements-tcfc.txt`。
优先复用匹配的 AnalogFlow GPU 环境；新建环境时需安装对应 CUDA 构建的 PyTorch 和锁定依赖。
依赖文件不包含离线 wheel。历史记录中的本机解释器路径仅供溯源。

## 5. GPU 回放与一次完整预测

在对应环境中运行指定电路；TCFC 使用其记录的环境：

```bash
python "$SKILL_DIR/scripts/acceptance.py" --gpu --circuit NMCNR --out /tmp/rcpredict-acceptance-nmcnr
```

生成归档样例的输入、预测与分数：

```bash
python "$SKILL_DIR/scripts/standard5.py" fixture --circuit NMCNR --output /tmp/rcpredict-n1.json
python "$SKILL_DIR/scripts/standard5.py" prepare --input /tmp/rcpredict-n1.json --output /tmp/rcpredict-request.json
python "$SKILL_DIR/scripts/standard5.py" predict --request /tmp/rcpredict-request.json --response /tmp/rcpredict-response.json
python "$SKILL_DIR/scripts/standard5.py" score --input /tmp/rcpredict-n1.json --request /tmp/rcpredict-request.json --response /tmp/rcpredict-response.json --output /tmp/rcpredict-scores.json
```

`fixture` 导出的是归档样例。真实候选请使用下面的真实 N1 流程。

## 6. 真实寄生性能预测与 DE 回灌

```mermaid
flowchart LR
  A[DE 候选完整尺寸] --> B[P1 宽度及网格过滤]
  B --> C[真实 N1 原理图仿真]
  C --> D[尺寸 + TT8]
  E[固定 TabPFN + 电路上下文] --> F[标准 RC 五角稳定性预测]
  D --> F
  F --> G[方向性误差修正与 Strategy B 打分]
  C -->|非稳定性指标| G
  G -->|父代与试验个体比较| A
  G --> H[选定完整尺寸后独立物理验证]
```

1. 接收端 DE 在原始参数框和网格内执行 P1 宽度过滤，再对接受的完整 sizing 跑真实 N1。
2. 从该 N1 job 读取实际 `vars.spice` 与 `judge_result.json`，导出经核对的候选输入。
3. 按上面的 `prepare → predict → score` 调用，得到五角预测及 Strategy B fitness。
4. 将 fitness 交给接收端 DE 现有的父代/试验个体字典序比较，保留原 tie policy 与槽位预算。
5. 选定尺寸后由真实 AnalogFlow Chain 执行 DRC/LVS、同源有效 PEX 与标准 RC 五角 POST。

**真实 N1 导出示例**，路径应指向你实际完成的同一个 job：

```bash
python "$SKILL_DIR/scripts/export_n1.py" \
  --circuit NMCNR --candidate-id e000 --generation 0 \
  --sizing /absolute/path/to/projected_sizing.json \
  --n1-vars /absolute/path/to/n1_job/vars.spice \
  --n1-report /absolute/path/to/n1_job/presim/judge_result.json \
  --output /tmp/rcpredict-real-n1.json
```

`--sizing` 接受完整参数 JSON 或数值型 `vars.spice`；`--n1-vars` 必须来自实际 N1 job。
数值导出器不隐式转换 SPICE 表达式或 `u/n` 后缀。输出统一沿用原合同单位。
细节、多候选批处理和 DE 接线见 **[使用流程指引](docs/USAGE_ZH.md)**。

## 7. 作为 Skill 安装

将 `skills/analogflow-standard5-tabpfn/` **整个目录**复制到接收端的 skill 目录，
例如 `~/.codex/skills/analogflow-standard5-tabpfn/`。保留上下文、脚本和校验清单，
按接收客户端要求重新加载 skill。权重继续由环境变量指向本地文件。

在接收端 Agent 中调用：

```text
使用 $analogflow-standard5-tabpfn，先执行 CPU 与 GPU 迁移验收，
再按本项目指引把真实 N1-TT8、标准 RC 五角预测和 Strategy B 打分接入现有 AnalogFlow。
```

也可从 Release 下载
[可安装轻量 Skill 包](https://github.com/qlf2228622081-cmyk/qlf-RCpredict/releases/download/v1.0.0-standard5/analogflow-standard5-tabpfn-v1.0.0.tar.gz)
及其 `.sha256`，校验后解压使用。

## 8. 已有验收与结论范围

- 四电路共 32 个归档候选、640 个五角稳定性预测，在记录的本机运行环境中回放差值为 0。
- CPU 测试覆盖文件校验、同候选尺寸/N1 对应、缺角、错误响应、上下文重合及真实 N1 导出。
- 预测容差与原始运行记录见 [验收记录](skills/analogflow-standard5-tabpfn/references/acceptance.json)。
- 上述结果证明样例迁移一致性；接收机器仍需自行验收。
- 本仓库没有新 DE 终点的真实 PEX/POST 签核。TCFC 旧 A/B 端点未改变且代理不可行的结果保留。

方法说明：[method.md](skills/analogflow-standard5-tabpfn/references/method.md)；
英文接口说明：[integration.md](skills/analogflow-standard5-tabpfn/references/integration.md)；
许可及归属：[LICENSES.md](LICENSES.md)。

## 9. 重建固定发布包

维护者可在本地执行以下命令，输出轻量 skill 包、单独的许可权重包及各自 SHA256 到 `dist/`：

```bash
python3 tools/build_release.py --model-path /absolute/path/to/tabpfn-v3.5-20260909.safetensors
```

脚本只接受已锁定的权重，执行本地打包并生成五个传输分片及 `MODEL_PARTS.json`，
不上传、不下载、不升级模型。`tools/assemble_weights.py` 用于逐片校验并重建原压缩包。
