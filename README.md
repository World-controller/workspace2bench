---
license: apache-2.0
text:
  conversational:
    languages:
    - en
    - cn
    type:
    - task-qa
    size_scale:
    - 0-100
language:
- zh
- en
tags:
- agent
- evaluation
- scientific-computing
configs:
- config_name: default
  data_files:
  - split: development
    path: runs/v04-llm-baseline/dataflow/development.jsonl
  - split: heldout
    path: runs/v04-llm-baseline/dataflow/heldout.jsonl
---

# Workspace2Bench v0.4.0

[GitHub](https://github.com/World-controller/workspace2bench) · [魔搭](https://modelscope.cn/datasets/GoAndRun/workspace2bench)

把真实科学观测与多文件分析流程转成可重置 Agent 任务：检查数据/代码、修复声明的处理逻辑、实际执行工作区脚本、独立分项评分、保留成功与失败轨迹，并输出可接 DataFlow 的数据。核心只需 Python **3.9+ 标准库**。

**v0.4.0 已完成工程与真实基线的交叉核验，并在 GitHub、魔搭同步开源。** 本版包含九任务、三类场景，覆盖生态观测、河流水文和地震目录。真实双模型各跑九题一次：`gpt-5.4-mini` 通过 5/9，`gpt-5.4-nano` 通过 1/9；18 次尝试及全部失败完整保留，详见[双模型报告](V04_LLM_COMPARISON_REPORT.md)。工程记录见 [V04_REPORT.md](V04_REPORT.md)；报告保留生成时的阶段记录，当前发布状态以本页和 Git 提交为准。历史 v0.3.1 四次尝试单独统计。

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

默认拒绝网络模型配置；显式 `--allow-network` 后才可按计划使用 OpenAI-compatible / 魔搭 API。Key 只读指定环境变量，沿用禁止自动重定向的私有客户端。每次重新 reset，完整保留请求失败、Agent 失败及配置缺失；汇总同任务覆盖、通过率、已报告 Token/未知次数和耗时，不把脚本当模型或把未测值补零。

本轮用实际安装的 `open-dataflow==1.0.13` FileStorage 实测读取→本项目确定性过滤器→官方缓存写出。公开的 18 条真实运行记录严格筛出 2 条 development Agent 成功训练候选，均来自 penguins-2008，分别对应两个被测模型；12 条失败和 4 条 heldout 成功均不进入训练候选。完整记录与过滤结果见 [DataFlow 导出](runs/v04-llm-baseline/dataflow/README.md)及[双模型报告](V04_LLM_COMPARISON_REPORT.md)。历史 v0.3.1 四次尝试与九任务受控轨迹的验证单独统计，不与本轮混算。完整依赖、协议与复现方式见 [DATAFLOW_COMPAT.md](docs/DATAFLOW_COMPAT.md)；实测范围为上述 Storage 与过滤组合。

## 开发辅助与透明披露

陈龙武以个人身份参赛，负责目标与方向决策、执行授权和发布确认。代码实现、测试编写、文档整理及交叉核验主要由 Codex 编程 Agent 与分工协作的 AI Agent 完成，本项目的开发过程高度依赖 AI。本文及阶段报告中的独立审计指不同分工 Agent 的交叉核验，结合实际执行的测试、回放与复评分，不代表人工逐行审核。

开发辅助工具与被测模型分开标注：`gpt-5.4-mini`、`gpt-5.4-nano` 是本轮真实 Agent 基线的评测对象，其返回版本和用量见运行记录。开发端具体模型版本未完整留存，不推测版本或代码生成比例。受控脚本轨迹始终保留来源标签，不计作真实 LLM 实跑。

## 历史兼容与发布范围

`v03-demo` / 默认 `reproduce-clean` 仍为原三份 CC0 任务；旧合成仿射 `demo` 见 [v0.1 指南](docs/V01_GUIDE.md)。NIST 的 `v02-demo` 需用户自行具备权限和本地缓存，不能据可选旧接口宣称 NIST 可再分发。

`release --with-v04` 生成的基础代码/任务包只包含白名单代码、来源/许可与九份重建任务，不自动复制 runs、密钥、本地配置或历史 NIST 目录。本次已过审的真实基线发布另外包含 `runs/v04-llm-baseline/` 下的 18 次尝试及 DataFlow 导出。旧 v0.3.1 轨迹与相应报告保留在 Git 历史，不占用当前文件树；历史结果不会自动变成新版本模型成绩。当前 README 是发布后的说明修订，既有代码、数据、轨迹和已审 ZIP 保持原样。
