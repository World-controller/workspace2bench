# 首批真实 LLM Agent 基线（2026-12-27，独立审计通过）

三份 CC0 工作空间均已请求真实模型并完成工具执行：**任务通过 2/3**。全部四次尝试均保留：两次成功、一次 Agent 策略违规、一次接口参数错误。包含接口失败的尝试通过率为 **2/4**；获得正常模型响应后的执行通过率为 **2/3**。这是小样本工程连通性基线，不外推为赛事成绩。

## 模型、接口与预算

- 授权通道：CC Switch 的 `OpenAI 官方 · Pro 赠金备用`，仅查询该唯一配置行。
- 请求模型：`gpt-5.4-mini`；18 次正常响应均声明模型为 `gpt-5.4-mini-2026-03-17`。
- 实际请求：`https://api.openai.com/v1/chat/completions`。CC Switch 配置的协议标记是 `openai-responses`；本工具使用该模型同样支持的 Chat Completions 接口，支持情况见 [OpenAI 模型文档](https://developers.openai.com/api/docs/models/gpt-5.4-mini)。模型名为服务返回声明，未作服务外部身份认证。
- 每次任务最多 16 次模型请求、32 次工具调用；单次请求 `max_completion_tokens=2048`、HTTP 超时 60 秒，无网络自动重试。每题最多两次尝试；本批企鹅 2007 两次，其余各一次。
- 首次请求带 `reasoning_effort=low`，实际返回 HTTP 400，错误参数为 `reasoning_effort`。保留失败后，第二批**省略该字段**；没有切换模型或服务。正常响应的 reasoning token 均报告为 0。
- 没有更改任务、评分器或初始提示来挽救失败；企鹅 2007 已用完两次预算，不继续追加尝试。

## 全部尝试

| 工作空间 | 次数 | 结果 / 分数 | 模型请求 / 正常响应 | 工具调用 | 服务报告 Token | Harness 秒 |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| penguins-2007 | 1 | environment_error / null | 1 / 0 | 0 | 未报告 | 2.038 |
| penguins-2007 | 2 | agent_error / 0 | 7 / 7 | 12 | 18,907 | 15.188 |
| penguins-2008 | 1 | success / 100 | 6 / 6 | 14 | 14,508 | 10.615 |
| portal-1977-1985 | 1 | success / 100 | 5 / 5 | 12 | 12,723 | 8.910 |

两次失败原因：

1. `3c1e806ae2c74a57971253d26dbc3f7e`：HTTP 400 `invalid_request_error`，`param=reasoning_effort`。没有正常模型响应或工具调用，环境故障分数为 null；Token 未报告，不能算为 0。
2. `3a13014628fa4dc888b49b7875481f0e`：模型对 `read_table` 发出了路径 `src/../?invalid`。工具返回 `path outside task workspace`，记录一次 `policy_violation`。会话之后继续并生成产物，但现有冻结规则对发生过策略违规的运行判 0 分，因此整次仍为失败，未改标为成功。

成功运行 ID 分别为 `a8a1ec7e9a734aed91ae6ff62b2efa64`（企鹅 2008）与 `86d3c41529c24cee8bf81fdbe527c1a6`（Portal）。两次成功均通过现有验证器的事件/消息配对、身份一致性检查与独立复评分。

## Token 与计时

18 次正常响应的 usage 汇总：输入 **45,090**，输出 **1,048**，合计 **46,138 Token**；其中输入缓存 Token **31,744**，reasoning Token **0**。缓存为输入子集，不另加到总数。每次请求都包含当时的上下文，累计输入不是去重后的文本量。另有一次 HTTP 400 未返回 usage，因此 46,138 是**已报告用量**，不是对未报告请求的账单估计；没有核对余额或美元扣费。

- 19 次模型请求尝试，18 次正常响应，38 次工具调用。
- 正常响应 HTTP 墙钟合计 **33.593 秒**；失败 HTTP 请求 **2.029 秒**。
- 四次 Harness 运行合计 **36.750 秒**，包含模型调用、工具执行与归档评分。
- 两批驱动程序各自的墙钟相加 **37.497 秒**，另含任务准备、验证、导出等；不包含两批之间修改参数与测试的人工/开发间隔。上述数字均不是完整开发耗时或纯模型生成时间。

原始分项 usage、每次请求耗时、工具请求/返回、产物和评分均在归档与 JSONL 中保留。

## 证据与导出

- 汇总入口：[`runs/llm-baseline-20261227/summary.json`](runs/llm-baseline-20261227/summary.json)。
- 统一审阅归档：[`runs/llm-baseline-20261227/attempts/`](runs/llm-baseline-20261227/attempts/)，四个运行均从原批次复制，运行 ID 不变，未重复计为新尝试。
- 全量 DataFlow 风格 JSONL：[`runs/llm-baseline-20261227/dataflow/records.jsonl`](runs/llm-baseline-20261227/dataflow/records.jsonl)，共 **4** 条：两成功、两失败；没有筛除失败。
- 发布附两批执行计划和摘要：[`batches/`](runs/llm-baseline-20261227/batches/)。原始驱动、重复审计副本与本地凭证扫描日志不随包发布；完整可复评分证据使用上面的统一归档。
- 只有成功的企鹅 2008 为 development 训练候选，共 **1** 条。Portal 属 heldout，即使成功也不进入训练候选；失败均不进入。两年企鹅仍属同一来源组，不能当作两项独立研究。
- 官方 DataFlow/pandas 本机未安装，本轮仅验证本项目 JSONL/FileStorage 契约与导出器，未运行官方完整 DataFlow 流水线。所有来源均在开发时可见，不能将此称作盲测泛化结果。

本地离线重新验证及导出（新目标目录）：

```sh
python3 -m w2b export-dataflow runs/llm-baseline-20261227/attempts runs/llm-baseline-review-export
```

## 凭证与代码增量

密钥从只读 SQLite 查询进入当前驱动进程内存及专用环境变量；命令行、计划、轨迹、报告不含密钥。只允许官方 HTTPS 端点；沿用 v0.3.1 私有 opener 拒绝所有自动重定向。工作空间子进程沿用有限环境，不继承该专用变量。错误只记录状态和白名单类型/参数，不保存任意 HTTP 错误正文、请求头或认证头；驱动退出前移除专用环境变量。

两个原始批次及最终审阅文件的凭证扫描匹配数均为 0，随后已通过独立安全审计；不存密钥或密钥摘要。发布前再次扫描完整待发布内容并拆包测试，详见随包 `PUBLICATION_VALIDATION.md`。

为本轮预算控制，在已审 v0.3.1 基础上仅给 `OpenAICompatible` 增加可选 `max_completion_tokens` / `reasoning_effort` 参数，保存无密钥的请求设置及 `finish_reason`，新增两项回归测试。新测试覆盖请求格式和非法上限拒绝；**当前工作区 142 项测试通过**（原已审版本为 140 项）。该客户端小增量与本报告均已独立复核通过。本次重新生成包含上述增量、CC0 材料与四条真实轨迹的新包；历史 87 文件包不含本次完整内容。
