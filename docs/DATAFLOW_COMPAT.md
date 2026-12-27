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
