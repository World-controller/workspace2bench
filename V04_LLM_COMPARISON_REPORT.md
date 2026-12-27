# v0.4.0 九任务双模型真实对比（本地候审）

2026-12-27。使用已授权的 OpenAI 官方 HTTPS 直连通道，基于零缺陷过审 v0.4.0 执行 **9 任务 × 2 模型 × 1 次 = 18 次**。mini 通过 **5/9**，nano 通过 **1/9**；合计六成功、十二 Agent 失败，全部保留，无环境请求故障。本轮不混入历史 v0.3.1 的四次尝试或任何受控脚本结果，尚未推送线上。

## 模型与固定预算

- 请求模型 gpt-5.4-mini / gpt-5.4-nano，服务分别返回 gpt-5.4-mini-2026-03-17 / gpt-5.4-nano-2026-03-17；全程 `https://api.openai.com/v1/chat/completions`，禁止自动重定向。
- 先各做一次无科学材料的 baseline_ping 工具兼容探测，均成功，共 282 Token；这两次不是正式任务或第 19/20 个任务样本。
- 每模型每任务一次，相同任务顺序、初始工作区、提示、工具 schema 与预算：最多16次模型请求、32次工具调用，每次 max_completion_tokens=2048，默认温度，省略 reasoning_effort，HTTP超时30秒。无自动重试、无结果后补跑；两组服务报告 reasoning_tokens 均为0。
- nano 当前[官方模型页](https://developers.openai.com/api/docs/models/gpt-5.4-nano)标记 Deprecated；本日探测与120次正式响应均实际可用，记录快照与日期，不将网页标签替代运行证据。mini 的[官方模型页](https://developers.openai.com/api/docs/models/gpt-5.4-mini)作为能力/标价参考。
- 使用已审 `w2b compare-models --allow-network`，未修改评分器、源码修复规则或客户端来改善本轮结果。

## 正式结果（不含两个探测）

| 模型 | 通过 | 正常模型响应 | 工具调用 | 已报告 Token | Harness秒 | 按标价估算USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| gpt-5.4-mini | 5/9 | 58 | 130 | 155,231 | 111.034 | 0.063983 |
| gpt-5.4-nano | 1/9 | 120 | 236 | 597,894 | 291.569 | 0.052437 |

| 任务 | mini 最终分/结果 | nano 最终分/结果 |
| --- | --- | --- |
| earthquake-2020-v4 | 100 / success | 0 / agent_error |
| earthquake-2021-v4 | 100 / success | 0 / agent_error |
| earthquake-2022-v4 | 100 / success | 0 / agent_error |
| cc0-penguins-2007 | 0 / agent_error | 0 / agent_error |
| cc0-penguins-2008 | 100 / success | 100 / success |
| cc0-portal-1977-1985 | 100 / success | 0 / agent_error |
| river-01578310-2020-v4 | 30 / agent_error | 0 / agent_error |
| river-01646500-2020-v4 | 0 / agent_error | 0 / agent_error |
| river-09380000-2020-v4 | 0 / agent_error | 0 / agent_error |

失败归因：

- mini：三次尝试出现源码/工具策略违规，按冻结规则最终判0；另一次 river-01578310 在错误流量单位下提交，得30分，清洗数据、代码修复、数值模型和报告未通过。没有为提高成绩放宽 AST/单位检查。
- nano：八次失败均曾触发策略违规，其中四次达到16回合上限，一次触发32次工具预算；这些是重叠标签，不另加成十三次失败。唯一成功任务为企鹅2008。源码替换失败、普通工具报错和策略违规的完整过程均在轨迹中，而非事后编造解释。
- 本批 mini 的已验证成功数更多、总 Token 与耗时更少；按当前任务集的成功产物成本，mini 约 $0.0128/成功任务，nano 约 $0.0524/成功任务。后续默认基线优先 mini，保留 nano 的真实失败用于检查工具接口与任务可完成性。当前仅九个有界多文件修复任务、各一次，不能外推为通用代码能力排名。

## Token、时间与成本边界

- gpt-5.4-mini：prompt 151,359、completion 3,872、total 155,231；其中cached输入 99,200，reasoning 0，未知用量尝试0。API请求墙钟合计 108.371秒。
- gpt-5.4-nano：prompt 581,813、completion 16,081、total 597,894；其中cached输入 466,816，reasoning 0，未知用量尝试0。API请求墙钟合计 288.447秒。

正式18次共 **753,125 Token、178次正常API响应、366次工具调用、402.603秒 Harness合计**。两个兼容探测另计282 Token，因此本轮全部已报告请求合计 **753,407 Token**。驱动墙钟含探测、准备、导出和扫描为407.762秒。Harness包含模型请求、工具与归档评分，不当作纯模型推理延迟；两组顺序执行、没有服务隐藏算力/延迟等成本承诺。反复传入上下文计入每次API输入，不是去重后的文本量。

按上述模型页本日标价、分别计算未缓存输入/缓存输入/输出：mini $0.75/$0.075/$4.50 每百万Token，nano $0.20/$0.02/$1.25。正式任务合计估算 $0.116420，含探测约 **$0.116621**。这是按已报告 usage 估算，不是余额或账单扣费，未查询赠金额度。

## 官方 DataFlow 读→筛→写

使用独立环境实际安装的 `open-dataflow==1.0.13`、pandas2.3.3、numpy1.26.4。对原始18归档和可发布路径脱敏副本分别验证导出，再用真正 FileStorage→本项目 VerifiedTrajectoryFilter→官方缓存写出；两边均读取18条、写出**2条训练候选**，运行ID一致：

- 2c18f06bb10345f29d4c525ec36b4223（mini，cc0-penguins-2008）；
- 845293b5a6e94bdba73c54eaa0e84e12（nano，同任务）。

两条是同来源/同任务的不同模型轨迹，不宣称两个独立研究。其余十二失败与四个 heldout 成功均不进入候选，四个来源项目组没有跨split。完整18条在 dataflow/records.jsonl 保留；training_candidates 与官方筛出JSONL是同两条候选的不同表达，不累加数量。Token未知值不会补零，整数类型在官方缓存保留。

这验证官方 Storage 与本项目确定性筛选器组合，未运行上游全部算子/LLMServing。核对入口：[官方集成摘要](runs/v04-llm-baseline/official-integration.json)、[官方输出](runs/v04-llm-baseline/official-training-candidates.jsonl)。

## 真实性、隐私与可复现发布

本地原始运行保留于 `runs/v04-llm-official-20261227/`，不改写、不删除失败。发布目录 [runs/v04-llm-baseline/](runs/v04-llm-baseline/) 含全部18份归档（任务快照、产物、trace、run、grade）、计划、汇总、两个独立探测与完整DataFlow导出。

原始路径日志中有本机目录前缀，可发布副本仅将项目/用户目录前缀换成 `<PROJECT>` / `<HOME>`，共8个文件；详见 [REDACTION.json](runs/v04-llm-baseline/REDACTION.json)。原始目录不动；运行ID、数值产物、分数/结果、工具链接、服务模型、Token和时间不变。路径副本也全部通过归档验证和独立复评分。可重跑计划将本机绝对任务路径改为包内相对路径，并改读通用 W2B_API_KEY；没有密钥值。

Key只从唯一授权的官方通道在进程内存/专用环境变量中使用，未进入请求上下文、命令行、轨迹、日志或公开包；仅查询该通道，未读取其他公司/内网/中转通道。模型子工作区执行沿用有限环境，不继承该变量；驱动结束移除变量。原始实验675个文件对已授权Key原字节、URL编码与Base64匹配为0；最终发布树与ZIP再扫描，结果见下方执行记录。驱动/凭证库/私人联系方式不发布。

原始科学来源与许可沿用 [THIRD_PARTY_DATA.md](THIRD_PARTY_DATA.md)：CC0与USGS公共领域观测、Apache-2.0代码；严格排除NIST原始数据/轨迹及其他项目。任务源码仅修复声明字面量，真实执行受限脚本；本轮不是任意工作空间自动转换或自由代码合成评测，也不是预冻结盲测。

复验（离线，不请求模型）：

```sh
python3 -m unittest discover -s tests -v
python3 -m w2b export-dataflow runs/v04-llm-baseline/runs NEW_EXPORT
python3 -m w2b dataflow-prepare runs/v04-llm-baseline/runs NEW_PIPELINE --official
```

需要显式授权真实重跑时，先在环境变量设置自己的Key，再执行 `compare-models runs/v04-llm-baseline/request-plan.json NEW_RESULTS --allow-network`；模型服务可用性以届时真实响应为准。

## 本轮交付记录

- 工作区167项测试通过、0 skip、0失败（36.553秒）；代码与评分器沿用已审v0.4.0，本轮没有修改可执行模块。
- 从含本轮18轨迹的新白名单包独立解包：发现167项，131通过、36项可选NIST兼容测试明确skip、0失败（30.949秒）；不把skip算通过。
- 解包后全部18份归档通过身份/消息/终态验证与独立复评分；重新导出的18条JSONL与随包records逐字节一致，训练候选严格2条。
- 原始实验与可发布副本分别用真实官方FileStorage读→筛→写，均18输入/2候选，候选ID一致。完整数据从不按成功筛除失败。
- 最终包 `dist/workspace2bench-0.4.0-llm.zip` 为543个白名单文件，包含代码、9任务、18轨迹、两个独立探测、报告、完整DataFlow及官方筛出结果；无NIST原始数据/轨迹、凭证库、私有驱动、其他项目或编译缓存。
- 最终发布树与ZIP成员按授权Key原字节/URL编码/Base64扫描均0匹配；通用长凭证/私钥模式、已知私人联系信息/用户目录前缀、生产证据内网URL候选均0。源码的loopback回归夹具/示例不作生产端点。无密钥或其摘要被保存。
- 与已拆包测试的候选包相比，最终包只更新此报告的交付记录文字；代码、数据、18轨迹与其余文件字节一致。本轮不使用Chrome、不推送线上；交总统筹师安排独立审计后再发布。
