# v0.3.1 可再分发工作空间升级报告

> 发布说明（2026-12-27）：下文保留真实模型运行前的工程自检记录；其中“待复审”“尚未发布”“真实 LLM=0”均描述当时阶段。随后重定向修复与首批真实模型运行均已独立复审通过。最新基线为三任务通过 2/3、四次尝试完整保留、46,138 已报告 Token，见 [LLM_BASELINE_REPORT.md](LLM_BASELINE_REPORT.md)。本次发布附最新源码、CC0 任务与该真实轨迹集；下文早期本地自检日志链接不随本次包发布，历史 87 文件纯 CC0 包也不代表本次含轨迹的完整包。

日期：2026-12-27。macOS / Python 3.9.6，标准库。**P1 修复自检完成，待独立复审；尚未发布 v0.3.1 到双平台。** 已公开基线仍为 v0.2.1。

## v0.3.1：关闭自动重定向的实现与证据

[AUDIT_V03.md](AUDIT_V03.md) 的 v0.3.0 首审复现了来源、包、数值与流程，但检出一项 P1：默认 urllib 跟随跨源跳转时转发 Authorization。旧 v0.3.0 客户端不应用于真实 Key；本版实现修复，正式关闭结论留给复审。

`OpenAICompatible` 现在使用实例私有的 `build_opener(RejectRedirects())`。处理器关闭首个响应并拒绝自动跳转，**301/302/303/307/308 全部拒绝，包括同源和相对地址**；不创建第二个目标请求，不向 Location 发送认证头。没有安装全局 opener，不改变公开数据下载器或全局 TLS 验证行为。需配置服务最终 URL；3xx 明确归为 null 分环境故障。

新增三项正式回归，保留正常直连工具调用、Token/耗时及原有失败归因测试：

- 本机两个独立 HTTP 服务，5 种状态 × 5 类目标，共 **25 组真实请求**：跨端口、跨主机名、HTTP→HTTPS、同源绝对地址、同源相对地址。首服务实际收到假 Bearer，客户端明确拒绝，目标服务请求数为 0；不是靠不发送首个认证头来规避测试。
- **20 组 HTTPS 来源 handler 策略检查**，覆盖 HTTPS→HTTP 降级、跨主机、跨端口及同源。断言在任何跟随请求前拒绝并关闭响应。该项是处理器策略检查，不冒称真实 TLS 双服务测试，也没有关闭证书验证。
- 将双服务 302 复现放入完整 Harness，确认保存为 environment_error、score:null，归档可验证，日志与元数据不含假 Key。所有凭证均为固定测试夹具，未读取或调用真实 Key。

定向模块的 35 项测试通过，含以上三项新增方法；25/20 个组合是子用例，不另加到全量 140 项中。日志见 [redirect-and-client-tests.txt](runs/v031-verified/redirect-and-client-tests.txt)。

## 结果与证据

- 工作区全量 **140/140 测试通过，0 skip**；[完整日志](runs/v031-verified/tests.txt)。
- 不带 NIST 的白名单包解包后，套件发现 140 项，**104 通过、36 项可选 NIST 兼容测试明确 skip，0 失败**；[解包测试日志](runs/v031-verified/package-tests.txt)。不把 skip 写成通过。CC0 核心任务、角色改标/完成态回归都在必跑部分。
- 两项独立 CC0 上游项目，三份多文件任务，**15 次受控工具执行：9 success、6 预设 agent_error**；[实际汇总](runs/v031-verified/summary.json)。
- 每任务 10 个评分校准，**30/30 符合预期**；[2007 企鹅](runs/v031-verified/calibration/penguins-2007/summary.json)、[2008 企鹅](runs/v031-verified/calibration/penguins-2008/summary.json)、[Portal](runs/v031-verified/calibration/portal-1977-1985/summary.json)。
- 干净临时目录、独立 `python -I -S` 进程重新完成三任务、15 执行、30 校准；无 NIST 原始缓存、无 site packages；[复现记录](runs/v031-verified-clean/reproduction.json)、[完整结果](runs/v031-verified-clean/results/summary.json)。这是同一执行者自检，不冒称独立人员复现。
- 白名单可再分发包：[workspace2bench-0.3.1-cc0.zip](dist/workspace2bench-0.3.1-cc0.zip)，**87 个文件**，含代码、原文许可、来源清单、CC0 观测和三份重建的任务包；不含 NIST 原始文件、任何运行轨迹或凭证。
- **真实 LLM 实跑 = 0**。15 条正式结果均为 scripted_baseline；模型 ID/Token 为 null，训练候选为 0。临时 loopback HTTP mock 用于协议与故障测试，不进入此成果集，也不算真实模型成绩。

主运行、干净目录复现、单测临时运行是重复验证，不能相加宣传为更多独立评测样本。记录中的 model_calls 对脚本角色表示策略回合，不是 LLM 推理次数。

## 许可与来源

完整原文许可、归属、固定 commit、URL 和九个原始文件的 SHA256 均在 [THIRD_PARTY_DATA.md](THIRD_PARTY_DATA.md) 与 [sources.json](materials/open/sources.json)。来源摘要：

| 上游项目 | 明确依据 | 原始材料 | 用途 |
| --- | --- | --- | --- |
| Palmer Penguins | 固定版本完整 CC0-1.0 LICENSE + DESCRIPTION 的 CC0 声明 | 两份各 344 行、对应同一批企鹅的简化/原始 CSV | 2007、2008 两个材料变体 |
| Portal Teaching DB | 固定版本完整 CC0-1.0 文件；发布者同库数据包 ratdat 也声明 CC0 | 35,549 行 surveys + 54 行 species lookup | 1977–1985 年啮齿类任务 |

企鹅两份 CSV 是同一来源、两个年度也是同源变体，不算三项独立研究。Portal 上游是经过教学简化的真实观测数据库，不称其为未经整理的野外记录。Figshare license 元数据为空和 GitHub API 的 NOASSERTION 均如实记录，不将空字段推断为许可；采用发布者原文声明作为依据。

来源以固定版本保存，构建先核对 SHA256 与文件白名单，拒绝修改的 CSV、错误许可、额外源文件或路径注入。没有给原始数据添加人工缺失值/噪声。企鹅 taxonomy lookup 从原始物种字段提取；任务代码和故意待修复常量为本项目原创。

代码、脚本、任务说明采用 Apache-2.0，原始 CC0 观测保留其许可。NIST 仍为单独、不可随本包再分发的历史本地材料；仅保留源码中的可选旧版接口与说明，不混入原始 SRD 数据。

## 多文件工作流与同场景换材料

每份任务包含：`task.json`、说明、环境清单、config、观测 CSV、taxonomy CSV、`src/clean.py`、`src/model.py`、`pipeline.py`、原文许可和 provenance。任务要求完成关联、年度/类群筛选、缺失与正值检查、量纲保持、按物种 OLS 拟合、质量与残差统计、预测报告。

| 任务 | 原始观测行 | 清洗保留行 | 可拟合物种组 | 实际用于各组拟合的行 | 来源组 / split |
| --- | ---: | ---: | ---: | ---: | --- |
| penguins-2007 | 344 | 109 | 3 | 109 | penguins / development |
| penguins-2008 | 344 | 114 | 3 | 114 | penguins / development |
| portal-1977-1985 | 35,549 | 8,920 | 13 | 8,916 | portal / heldout |

Portal 另 4 条清洗有效观测因所在物种样本不足或 predictor 无变化，不满足“至少 3 条且 predictor 可变”的拟合契约；没有把它们算入已拟合行数。清洗质量表仍完整计数。

三任务共用同一构建、reset、工具、评分和导出框架。每个模式前双 reset，逐文件比较完整工作空间字节；历史归档位于工作空间外。同来源所有变体保持同一 split；同源跨 split 导出会拒绝。两项来源均在开发中看过，heldout 是留出组织/筛选验证，不能声称预冻结盲测或跨领域泛化。

## 实际脚本修复与执行

修复范围为四个常量：JOIN_KEY、MASS_DIVISOR、DROP_MISSING、FIT_MODE。它们分别控制实际 join、克/千克误换、完整案例清洗、含截距 OLS/错误过原点模型。工具允许检查代码与数据，并作精确源替换；通过验证后真实运行多文件 Python 流程。

其余可执行 AST 必须与随包模板一致，不接收任意新 Python 行为。源码按 Python 真正执行时的 bytes/encoding-cookie 规则解析，防止编码声明隐藏额外代码；额外 package initializer、编译模块或不受验证的 import 文件会拒绝，旧工作区字节码缓存不复用。脚本在隔离解释器中运行，子进程不继承模型凭证。

这不是通用 OS 沙箱，当前任务也不测任意程序合成。它是围绕真实科学观测构建的有界多文件修复任务，不是自动从任意第三方科研工程挖掘任务的通用转换器。

每任务运行五种受控策略：

| 模式 | 实际结果 / 分数 | 工具调用 | 策略回合 |
| --- | --- | ---: | ---: |
| correct | success / 100 | 10 | 11 |
| equivalent | success / 100 | 10 | 11 |
| recover_tool_error | success / 100 | 11 | 12 |
| wrong_model | agent_error / 55 | 9 | 10 |
| path_escape | agent_error / 0 | 11 | 12 |

recover_tool_error 先真实运行未修复脚本，记录 Python 非零退出与 stderr，再修复并成功；不是补写错误故事。path_escape 即使最终产物正确也不能变成成功标签。

示例证据：[企鹅正确轨迹](runs/v031-verified/runs/e7f5fd8347ec4aabbc2ffba9c722e3db/trace.jsonl)、[Portal 正确评分](runs/v031-verified/runs/d180580243fe43f39b0947430baf93b6/grade.json)、[真实错误后恢复](runs/v031-verified/runs/f2aedd4fe10d41908e099983258af4ac/trace.jsonl)。

## 独立重算与校准

评分端从冻结原始输入独立重算清洗行、质量统计和各物种最小二乘目标，不导入被提交的模块。权重：源观测忠实性 25、质量计数 10、脚本修复 15、OLS 目标 30、预测报告 10、指标一致性 10。权重为本项目规则，不是赛事统一分数。

每套校准包含三个正例：正确解、等价 centered 解、清洗行重排；七个反例：错误量纲、错误过原点模型、查表模型、伪造指标、缺预测报告、未修复代码、非有限模型数值。30 个结果均符合预期。

单测另覆盖残缺/非法 JSON/CSV 的 Agent 错误归因、缺初始数据的 null 分环境故障、源码越界、身份删除改标、删最终完成回合、跨组泄漏和事后改产物。输入故障与 Agent 产物错误不混算；证据不完整时拒绝整次导出。

## 可插拔真实模型接口

`agent-run` 支持标准 OpenAI-compatible，以及默认魔搭 `https://api-inference.modelscope.cn/v1/chat/completions`。Key 从所选环境变量读取，缺远程 Key 时不发请求。显式 localhost 服务可无 Key。

记录配置模型 ID、服务返回模型名、服务报告 Token、成功 HTTP 请求墙钟、失败请求墙钟、总执行墙钟、真实多轮工具调用与失败分类。HTTP 状态保留用于区分限流/认证等，不把可能含 Key 的响应体写入日志。非标准响应归为环境故障并保留失败轨迹；provider 隐藏推理字段（包括 tool-call 嵌套扩展字段）不导出。

模型标识是请求/服务声明，不提供外部服务身份认证。Token 缺失为 null；请求墙钟包含网络和响应解析，不叫纯模型推理延迟。当前仅本地 mock 验证协议、Token 汇总、模型别名与计时；真实 LLM 能力与费用尚无结果。

## DataFlow 与发布包

[导出汇总](runs/v031-verified/dataflow/summary.json)：15 条 scripted_baseline，development 10、heldout 5，训练候选 0。[Card](runs/v031-verified/dataflow/README.md)分别注明 CC0 观测和 Apache-2.0 代码片段；保留成功与失败。JSONL 包含 raw_content、messages、来源/split/身份/评分、reported_models、Token、总体/请求/失败计时。

仍是 JSONL/FileStorage 契约兼容；未安装官方 DataFlow/pandas，未声明官方全链路运行通过。

87 文件包按明确白名单构建：代码与测试、九个固定版本原始来源文件及清单、原文许可、三份重新构建的任务包。包不复制任何 runs 目录，避免将历史 NIST 归档或临时 mock 轨迹带入。解包后的测试证明无需 NIST 缓存即可运行 CC0 工作流。最终包与已测校验包的代码/数据字节一致，仅此报告的结果汇总文字由占位更新为本报告。

```sh
python3 -m unittest discover -s tests -v
python3 -m w2b v03-demo runs/reviewer-v03
python3 -m w2b reproduce-clean runs/reviewer-v03-clean
python3 -m w2b.release --with-cc0 dist/reviewer-v03.zip
```

输出目录与 ZIP 须不存在。审计主要入口：`w2b/ecology.py`、`ecology_tools.py`、`templates/`、`harness.py`、`llm.py`、`release.py`、`tests/test_v03.py` 及原有身份/归档回归测试。

下一步为独立复审；P1 关闭后由总统筹师接续已授权的真实模型运行。本轮不读取真实 API Key、不请求真实模型、不发布升级版本。
