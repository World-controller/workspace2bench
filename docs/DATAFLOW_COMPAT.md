# v0.4.0：官方 FileStorage 实测与多轮轨迹筛选

本轮在独立 Python 3.11 环境实际安装 PyPI `open-dataflow==1.0.13`、`pandas==2.3.3`、`numpy==1.26.4`，使用真正的 `dataflow.utils.storage.FileStorage` 读入既有四次真实基线归档的验证导出，再运行本项目原创 `VerifiedTrajectoryFilter.run(storage.step())` 并由官方 Storage 写出 JSONL 缓存。**四条全保留，唯一训练候选输出一条，ID 为 a8a1ec7e9a734aed91ae6ff62b2efa64，Token=14508（整数）**。没有改写/伪造 DataFlow 模块，没有调用 LLM。

这是官方 Storage + 本项目确定性筛选算子的真实接通；未运行上游全部算子或 LLMServing 推理流水线，不宣称完成整个 DataFlow 功能验证。此前“未安装/未实测”描述保留在下文历史记录中，已由上述实测补齐 Storage 范围。

首轮接通暴露 pandas 将可空 Token 整数提升为 float/NaN；适配器现在把整值 float 还原为整数、NaN 还原为未测 null，并在官方缓存写出时使用 nullable Int64，避免把未知用量补零；新增回归覆盖该边界。原始失败导出与日志保留在本地，不覆盖。

## 接口与离线复现

`python3 -m w2b dataflow-prepare RUNS NEW_DIR` 先验证所有归档，再输出完整 `verified/records.jsonl`、按来源 split 的全量文件，以及保守筛选的 `training_candidates.jsonl` 和 `integration.json`。训练候选保留 messages、raw_content 和来源/运行/模型/用量 metadata；仅 verified Agent success + development + 明确允许再分发，脚本与 heldout 不进入。候选标记是本项目字段，不冒充 DataFlow 官方统一 Agent schema。

核心标准库环境不要求 DataFlow。复现官方 Storage 边界可创建独立环境并安装固定的最小依赖集合（不安装 GPU 或完整上游算子依赖）：

```sh
python3.11 -m venv .venv-dataflow
.venv-dataflow/bin/python -m pip install --no-deps -r docs/requirements-dataflow-v04.txt
.venv-dataflow/bin/python -m w2b dataflow-prepare RUNS NEW_DIR --official
```

缺少官方依赖时显式失败并保留已验证导出，不把契约 double 测试说成官方集成通过。本轮最小环境只用于文件 Storage 与本项目过滤算子；完整上游功能需按其官方依赖另行配置。

## 批量模型评测

`python3 -m w2b compare-models PLAN NEW_DIR` 默认拒绝所有网络模型配置；只有显式 `--allow-network` 才能执行已配置的 OpenAI-compatible / 魔搭模型（Key 仅从指定环境变量读）。本轮只运行 correct / wrong_model 两种受控策略，各九任务、重复两次，共36次；它们不是真模型对比成绩。

计划字段：`tasks`（相对计划文件的 bundle 路径列表）、`providers`、`repeats`（1–2）、`max_turns`（≤20）、`max_tool_calls`（≤48）。provider 采用 `{id, kind:"controlled", mode}`，或 `{id, kind:"modelscope"|"openai", model, base_url?, api_key_env?, max_completion_tokens?, reasoning_effort?}`。临时配置不包含密钥值。每次运行重新 reset，逐次写计划/结果，保留环境与 Agent 失败；配置缺 Key 也记入比较表，不能默默少算。服务模型声明、Token 未测次数、完整覆盖率与累计耗时分别报告；同任务同声明预算不代表服务隐含算力或延迟等成本。

参考：[DataFlow 官方仓库](https://github.com/OpenDCAI/DataFlow)、[Storage 文档](https://opendcai.github.io/DataFlow-Doc/en/guide/first_pipeline/)。

---

# DataFlow 接口范围

v0.3.0：CC0 多文件任务导出同时保留 `reported_models`、`timing.harness_seconds` 与每个成功 HTTP 请求的 `timing.api_request_seconds`。受控脚本的服务模型集合和 HTTP 计时列表为空，Token 为 null；不能把策略回合数误当作真实 LLM 次数。CC0 观测与 Apache-2.0 脚本/代码片段在 Card 中分别标注许可。含 NIST 的旧导出继续标为不可公开的本地结果。

依据 [OpenDCAI/DataFlow 官方仓库](https://github.com/OpenDCAI/DataFlow)，2026-12-27 查阅了固定版本 [`4fd883e2e72f83d46e33f19b22522509432bf133` 的 storage.py](https://github.com/OpenDCAI/DataFlow/blob/4fd883e2e72f83d46e33f19b22522509432bf133/dataflow/utils/storage.py)。未复制第三方代码；本地适配器为原创实现。

该版本 `FileStorage` 接收 `first_entry_file_name`、`cache_path`、`file_name_prefix`、`cache_type="jsonl"`，并使用 `step().read(output_type="dataframe")` 读取当前步。JSONL 入口最终按行读取 JSON records。DataFlow 不存在覆盖所有算子的单一 Agent 任务 schema，各算子选择自己的输入列。

## 本项目输出契约

`export-dataflow RUN_ROOT NEW_DIRECTORY` 生成：

- `records.jsonl`：每行一条已验证轨迹，保留成功和失败。
- `development.jsonl` / `heldout.jsonl`：按来源研究分组，组不能跨 split。
- `summary.json`：条数、角色、分组与训练候选数量。
- `README.md`：Dataset Card，列明来源、许可、策略身份、使用边界与真实统计。

每条记录的 `raw_content` 是文本字符串，适合以 `input_key="raw_content"` 接入文本算子。结构化字段同时包含 `messages`、`task_id`、`run_id`、`source_group`、`split`、`source`、`execution_role`、`model_id`、`outcome`、`score`、`verified_success`、`training_eligible`、`token_usage` 和 `checks`。

`training_eligible` 是本项目的筛选标记，不是 DataFlow 官方字段。仅 development、来源允许再分发、声明为 Agent 且验证成功的运行能标为 true；脚本、失败、heldout 均为 false。`model_id` 是调用者声明，不能当作外部服务的身份认证。数据集保留来源材料的许可，不整体改标 Apache-2.0。NIST SRD 140 来源未确认再分发许可，因此当前导出仅作本地评测，不能随代码公开，也不会标为可发布训练候选。

## 可选读取

在另行安装兼容 DataFlow 版本的环境中：

```python
from w2b.dataflow_export import open_in_dataflow
frame = open_in_dataflow("runs/my-v02-demo/dataflow/records.jsonl", "runs/dataflow-cache")
assert "raw_content" in frame.columns
```

本机未安装 DataFlow/pandas。已实测 JSONL 逐行解析、文本列类型、成功/失败保留、分组约束及筛选逻辑；**未实测官方 FileStorage 导入或完整 DataFlow 算子流水线**。因此本版称 JSONL/FileStorage 接口兼容导出，尚不能称官方全链路集成通过。接入新的算子还需按其输入列与版本做验证。
