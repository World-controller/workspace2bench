---
license: apache-2.0
task: other
language:
- zh
- en
tags:
- agent
- evaluation
- scientific-computing
---

# Workspace2Bench v0.4.0

[GitHub](https://github.com/World-controller/workspace2bench) · [魔搭](https://modelscope.cn/datasets/GoAndRun/workspace2bench)

把真实科学观测与多文件分析流程转成可重置 Agent 任务：检查数据/代码、修复声明的处理逻辑、实际执行工作区脚本、独立分项评分、保留成功与失败轨迹，并输出可接 DataFlow 的数据。核心只需 Python **3.9+ 标准库**。

**当前 v0.4.0 为本地候审升级，线上仍为已审 v0.3.1。** 本版九任务、三类场景，新增地震目录统计和河流流量分析；工程基础已独立过审。最新真实双模型18次实跑：gpt-5.4-mini 通过5/9、gpt-5.4-nano通过1/9，保留全部失败，详见 [双模型报告](V04_LLM_COMPARISON_REPORT.md)。该批结果待独立审计，尚未发布；早期工程记录见 [V04_REPORT.md](V04_REPORT.md)，历史v0.3.1四次尝试独立统计。

## 一键离线复现

选择不存在的目录或 ZIP：

```sh
python3 -m unittest discover -s tests -v
python3 -m w2b v04-demo runs/my-v04
python3 -m w2b reproduce-clean runs/my-v04-clean --suite v04
python3 -m w2b.release --with-v04 dist/my-v04.zip
```

发布包直接含 `tasks/任务名/`，可用 `reset` 进入干净工作区；九任务原始来源快照/许可随包提供，普通构建与运行不联网。显式来源获取脚本拒绝覆盖缓存。

## 九任务与科学计算场景

| 场景 | 材料变体 | 主要工作 | 来源分组 / split |
| --- | --- | --- | --- |
| 生态观测 | penguins-2007、penguins-2008、portal-1977-1985 | taxonomy 关联、缺失/单位清洗、按物种 OLS、预测/残差报告 | penguins / development；portal / heldout |
| 河流水文 | river-01646500-2020、river-09380000-2020、river-01578310-2020 | 站点与批准标记筛选、cfs→m³/s、日均流量积分、R7 分位数和月度报告 | usgs-nwis / development |
| 地震目录 | earthquake-2020、earthquake-2021、earthquake-2022 | USGS/mww 事件筛选、累计阈值计数、log10 频度拟合与完整报告 | usgs-neic / heldout |

同场景替换年度或站点材料，复用同一框架与场景处理脚本。四个上游观测项目分组不跨 split；九材料不是九个独立研究。所有来源在开发时可见，heldout 是来源分组与导出约束，不是预冻结盲测。

原创代码/说明采用 [Apache-2.0](LICENSE)，生态观测为 CC0-1.0，USGS 数值观测按其美国公共领域声明保留原文和归属，不改标 CC0。原文许可、来源 URL、筛选转换、来源 SHA256 见 [THIRD_PARTY_DATA.md](THIRD_PARTY_DATA.md)。NIST SRD 140 原始数据与轨迹继续隔离，不进入包。

## 工具、评分与等价解

每份初始工作区含配置、数据、独立清洗/建模脚本、pipeline、环境清单、说明与来源。工具提供 list_files/read_json/read_text/read_table/replace_text/run_pipeline；源码修改只允许已声明的少量字面量，其他 AST 必须与模板一致。通过校验后以隔离 Python 真执行脚本。当前衡量有界多文件流程修复与工具使用，不测任意程序合成。

评分器从冻结的输入独立重算，不导入提交模块。支持 centered 拟合、等价单位表达、清洗/报告行重排；拒绝伪造质量/指标、错误单位或计数、重复行、缺报告、未修复代码、查表模型和非有限值。合理数值误差采用相对容差；所有评分项通过才判 success。环境缺失/评分故障与 Agent 错误分开记录。

河流日均值代表一天而非点样本，积分用 86400 秒；缺失日不插补。地震拟合只描述本次 USGS/mww 快照的累计计数，不作风险预报或完备性断言。

reset 仅作用于工具拥有且任务身份匹配的工作区，拒绝符号链接和路径重叠；整个初始树需幂等恢复。轨迹记录工具请求/返回、真实错误、产物与身份；完成态需最终 assistant 消息，导出前逐次验证并重新评分。策略越界即使后来产物正确仍判失败。该有界校验不是通用 OS 安全沙箱，也不提供同权限全记录改写后的来源认证。

## DataFlow 与批量模型评测

```sh
python3 -m w2b dataflow-prepare runs/my-v04/runs runs/my-v04-pipeline
python3 -m w2b compare-models MY_PLAN.json runs/my-comparison
```

默认拒绝网络模型配置；未来显式 `--allow-network` 后才可按计划使用 OpenAI-compatible / 魔搭 API。Key 只读指定环境变量，沿用禁止自动重定向的私有客户端。每次重新 reset，完整保留请求失败、Agent 失败及配置缺失；汇总同任务覆盖、通过率、已报告 Token/未知次数和耗时，不把脚本当模型或把未测值补零。

本轮用真正安装的 `open-dataflow==1.0.13` FileStorage 实测读取→本项目确定性过滤器→官方缓存写出；历史四条真实记录严格只输出一条 development Agent 成功候选，九任务受控轨迹输出零训练候选。完整依赖、协议、计划字段与复现方式见 [DATAFLOW_COMPAT.md](docs/DATAFLOW_COMPAT.md)。这不等于实测上游全部算子/LLMServing 功能。

## 历史兼容与发布范围

`v03-demo` / 默认 `reproduce-clean` 仍为原三份 CC0 任务；旧合成仿射 `demo` 见 [v0.1 指南](docs/V01_GUIDE.md)。NIST 的 `v02-demo` 需用户自行具备权限和本地缓存，不能据可选旧接口宣称 NIST 可再分发。

`release --with-v04` 仅打包白名单代码、来源/许可与九份重建任务，不复制 runs、密钥、本地配置或历史 NIST 目录。历史真实 LLM 轨迹在已公开 v0.3.1 仓库单独保留；当前代码/任务 ZIP 不附这些重复归档。发布前需独立审计，版本报告中的历史结果不会自动变成新版本模型成绩。
