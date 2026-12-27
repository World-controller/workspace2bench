---
license: apache-2.0
task: other
language:
- zh
- en
tags:
- agent
- evaluation
- code
---

# Workspace2Bench v0.2.1

GitHub：https://github.com/World-controller/workspace2bench  
魔搭：https://modelscope.cn/datasets/GoAndRun/workspace2bench

v0.2.1 已通过独立复审：105 项测试、16 项校准及干净目录复现通过。当前真实 LLM 实跑为 0；仅发布纯代码与原创合成夹具。NIST 源数据及实际轨迹不随仓库分发。

将科学计算材料整理为可重置工作空间，用多步工具调用执行任务，再按产物自动评分、归档和导出。Python **3.9+**，运行与测试只需标准库，无 GPU 或外部服务依赖。

当前实测材料是 NIST 两项独立研究的真实观测：Misra1a（14 条吸附实验观测）与 Bennett5（154 条超导磁化观测）。任务工作空间、拟合器、工具 Harness、评分器与导出器均为本项目原创；工作空间是围绕公开材料构建的适配案例，不是两个外部完整工程的迁移成果。代码采用 [Apache-2.0](LICENSE)，NIST 材料属于 SRD 140，当前不具有已确认的开放再分发许可；代码发布包不含这些材料、任务副本或轨迹，见[数据处理说明](THIRD_PARTY_DATA.md)。

## 一键复现

进入本目录，选择不存在的输出目录。本机已保留本地源缓存；新代码包不带 NIST 数据，须先阅读官方条款并具备使用权限，再显式运行 `python3 -m w2b.acquire_nist` 或离线导入官方下载文件。测试和任务运行本身不自动联网：

```sh
python3 -m unittest discover -s tests -v
python3 -m w2b v02-demo runs/my-v02-demo
python3 -m w2b reproduce-clean runs/my-clean-reproduction
```

`v02-demo` 为两套材料分别构建任务、检查重复 reset、执行 5 种受控工具策略、做 8 项评分校准，并导出 DataFlow 风格 JSONL 与 Dataset Card。所有任务原文、初始文件、产物、逐步轨迹和评分均保留。已有目录不会被覆盖。

`reproduce-clean` 将代码和两份源材料复制到新的临时目录，以 `python -I -S` 启动另一进程，禁用 site packages 后执行相同全流程，再保存结果。这是同一执行者的干净目录自检，独立审计由另一位审计者完成。

本版真实记录见 [V02_REPORT.md](V02_REPORT.md)：105 项单测通过，2 套材料共 10 次受控运行，16/16 校准符合预期；**真实 LLM 运行数为 0**。受控策略执行了真实工具调用，但不代表模型能力成绩，Token 用量为 `null`。

## 任务、重置与评分

任务包由 `task.json`、`initial/` 和不放入初始工作空间的 `evaluation/` 组成。`initial/` 包含实际观测 CSV、公开起点与模型协议、环境清单、工作说明和分析入口。reset 只恢复本工具拥有且匹配任务的目录，拒绝符号链接、无归属目录和任务/工作空间/归档路径重叠。历史归档保存在工作空间外。

任务要求拟合指定非线性模型，并交付 `output/model.json` 和 `output/predictions.csv`。Misra1a 使用饱和指数模型；Bennett5 使用平移幂律模型。接受半衰期、指数参数等合理等价表达，不要求参数或文件与参考答案逐字相同。模型族与物理约束仍是任务要求，不接受查表或可执行表达式。

评分为结构与有限数值 20 分、参数物理范围 20 分、观测 SSE 达到 NIST 认证目标的 1.001 倍以内 40 分、5 个指定点的预测报告 20 分。四项全过才算成功。上述权重与容差是本项目规则，不是赛事统一评分。认证值不供拟合工具读取；拟合器只用观测、公开起点和模型族，采用原创阻尼 Gauss–Newton 求解。

分组单位为完整来源研究：Misra1a 属于 `development`，Bennett5 属于 `heldout`。同源的所有行及变体必须归在同一组，导出时拒绝跨组。两套任务都参与了开发自检，因此这里的 heldout 是数据组织与留出流程验证，不能当作盲测泛化结果。经典公开基准也可能存在于模型预训练数据中。

## 多步工具 Harness

提供标准 function-tool schemas：`list_files`、`read_json`、`read_csv`、`fit_model`、`write_json`、`make_report`。工具只能通过本 Harness 访问工作空间，写入仅限 `output/`，拒绝越界与符号链接；没有 shell 或网络工具。工具失败会返回到会话，允许下一步恢复；越权访问即使最后产物正确也不能变成成功训练数据。

无端点参数时 `harness` 使用明确标注的 `scripted_baseline`。配置真实模型须显式提供完整 Chat Completions URL 和模型标识；调用会发送工作区任务、工具 schema 和会话。密钥从所选环境变量读取，不放入轨迹参数。示例（替换端点和模型后才执行）：

```sh
python3 -m w2b reset runs/my-v02-demo/tasks/misra1a runs/my-v02-demo/workspaces/misra1a
python3 -m w2b harness runs/my-v02-demo/tasks/misra1a runs/my-v02-demo/workspaces/misra1a runs/my-model-runs --endpoint http://127.0.0.1:8000/v1/chat/completions --model YOUR_MODEL
python3 -m w2b export-dataflow runs/my-model-runs runs/my-model-dataset
```

默认最多 16 个策略/模型回合、32 次工具调用。`fit_model` 是已有数值求解工具，因此未来测得的是模型使用工具、交付和错误恢复的能力，不是模型自行实现优化器的能力。

每次运行保存 `run.json`、`trace.jsonl`、会话、任务快照、产物和分项评分。轨迹记录真实请求/返回与报错，不记录模型隐藏推理；HTTP 适配器仅保留 assistant 内容与工具调用，丢弃 provider reasoning 字段。模型身份是调用参数及服务返回的声明，不提供服务身份认证。

`success` / `agent_error` 用于已完成评分或执行预算失败；`environment_error` / `scoring_fault` 使用 `score: null`。策略和模型调用墙钟包含工具、HTTP 等待及最终归档评分，不是纯模型推理延迟。未报告的 Token 数保留 `null`，不替换成 0。

## 导出与证据检查

`export-dataflow` 导出成功与失败轨迹，提供 `raw_content` 文本列、`messages`、来源分组、split、角色、评分证据和用量。目录包含 `records.jsonl`、按 split 分开的 JSONL、`summary.json`、Dataset Card。详见 [DataFlow 接口说明](docs/DATAFLOW_COMPAT.md)。

导出前要求完整起始身份 schema、每条事件的角色/后端/模型身份一致、完整末尾 metrics，以及明确的无工具调用最终 assistant 响应；核对 run / trace / grade、事件与消息配对、调用计数和 Token 汇总；对正常完成的成功及失败产物重新评分。残缺归档（包括缺少 `run.json`）显式报错，整次导出在验证完成前不创建输出目录。只有开发组、来源允许再分发、声明为 Agent 且验证成功的记录能标为可发布训练候选；脚本与 heldout 记录始终不能。检查用于发现残缺或相互矛盾的本地证据，不是对同权限进程全面改写记录的防篡改认证。

当前工具层路径限制不是 OS 安全沙箱。旧 `run --command` 接口会执行普通子进程；真实对抗评测还需要独立权限或容器环境。

## 代码与历史入口

- `w2b/science.py`：材料适配、原创数值求解、非线性评分。
- `w2b/harness.py`：工具与 HTTP/受控策略、轨迹验证。
- `w2b/dataflow_export.py`：JSONL 导出与可选 FileStorage 读取。
- `w2b/v02.py`：校准、两材料同流程与干净目录复现。
- `tests/`：原流程、审计回归和 v0.2 功能测试。
- [v0.1 指南](docs/V01_GUIDE.md)、[历史结果](MVP_RESULTS.md)、[既有审计](AUDIT_MVP.md)。历史审计结论对应当时版本；v0.2.1 修复已通过独立复审。旧 v0.2.0 多步归档缺少必需身份锚点，当前验证器会拒绝，不能静默补字段后声称来源已验证。

## 代码发布包

```sh
python3 -m w2b.release dist/workspace2bench-0.2.1-code.zip
```

仅本地生成，不上传或发布。白名单包包括原创代码/合成夹具、测试、说明和显式下载脚本；不包括 NIST 源缓存与 `runs/` 中任何数据副本或轨迹。新使用者需自行取得材料并遵守官方条款。
