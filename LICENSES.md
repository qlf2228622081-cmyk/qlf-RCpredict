# 许可与来源

## TabPFN 模型

Release 中的固定基础权重来自 Prior Labs TABPFN-3.5，原始许可全文位于
[`skills/analogflow-standard5-tabpfn/licenses/TABPFN-3.5-LICENSE.txt`](skills/analogflow-standard5-tabpfn/licenses/TABPFN-3.5-LICENSE.txt)。
原始来源：<https://huggingface.co/Prior-Labs/tabpfn_3_5/raw/main/LICENSE>。

模型按该原始非商业许可分发。接收者的模型使用权由 Prior Labs 按适用许可直接授予，
本仓库不转授仓库所有者的单独授权。已有独立协议者按其适用条款使用。
完整模型许可、归属 NOTICE 及其责任条款同时放在权重压缩包内。

**原始要求的归属与责任声明：**

> The TABPFN-3.5 Model is licensed by Prior Labs GmbH under the TABPFN-3.5 Non-Commercial License.
> Copyright © Prior Labs GmbH 2026.
> THE SERVICES ARE PROVIDED FREE OF CHARGE: COMPANY SHALL NOT BE LIABLE FOR DAMAGES RESULTING FROM SLIGHT NEGLIGENCE. LIABILITY FOR GROSS NEGLIGENCE AND INTENTIONAL MISCONDUCT REMAINS UNAFFECTED.

这是项目特定的研究适配及上下文封装，不是 Prior Labs 官方产品。
基础 checkpoint 本身未改动；新增的是 AnalogFlow 输入、校准、打分与迁移工具。

## 项目代码、上下文与第三方环境

模块及上下文的上游来源、源文件和交付文件指纹见 skill 的 `SOURCE_PROVENANCE.json`。
该文件中的原工程路径是溯源元数据，不是安装所需的目录。
本次发布不擅自为上游代码、数据或电路 IP 增加新的统一 MIT/Apache 授权；现有权利和许可保留。
公开仓库本身不改变模型、PDK、EDA 工具或电路 IP 的使用条款。
相关授权问题可通过本仓库 Issues 联系维护者。

本仓库不含 PDK、EDA 程序、个人授权凭据、访问令牌或完整 Python 环境。
单独安装的第三方依赖遵循各自许可。
