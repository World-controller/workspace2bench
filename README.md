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

# Workspace2Bench v0.3.1

[GitHub 源码](https://github.com/World-controller/workspace2bench) · [魔搭数据集与任务](https://modelscope.cn/datasets/GoAndRun/workspace2bench)

把真实科学计算材料整理为可重置的多文件 Agent 任务：检查数据与代码、修复清洗/建模逻辑、实际执行脚本、独立复评分，再导出有来源标注的工具轨迹。Python **3.9+**，只需标准库。

本版包含两项独立 CC0 来源、三份任务和首批真实 `gpt-5.4-mini` 工具轨迹。源码与真实基线均已通过独立审计：本地 142 项测试通过，任务通过 2/3，四次尝试全部保留，累计已报告 46,138 Token。详见 [实跑报告](LLM_BASELINE_REPORT.md)；此前公开版本为 v0.2.1。

原创代码、脚本与任务说明采用 [Apache-2.0](LICENSE)，新增原始观测采用 **CC0-1.0**。来源固定 commit、原文许可、归属、URL 和 SHA256 均见 [THIRD_PARTY_DATA.md](THIRD_PARTY_DATA.md) 与 [sources.json](materials/open/sources.json)。受限 NIST SRD 140 原始材料不进入此版可再分发包。

## 一键运行

进入本目录，使用不存在的结果目录：

```sh
python3 -m unittest discover -s tests -v
python3 -m w2b v03-demo runs/my-v03
python3 -m w2b reproduce-clean runs/my-v03-clean
python3 -m w2b.release --with-cc0 dist/workspace2bench-0.3.1-cc0.zip
```

原始 CC0 文件随包提供，普通构建/测试/复现不联网。`materials/open/retrieve.py` 是重新获取固定版本的显式工具，拒绝覆盖缓存；通常不需执行。

`v03-demo` 构建三份任务、重复 reset 并比较全部初始文件、实际执行受控工具策略、运行评分校准和导出 JSONL。每次运行保留 run ID、消息、工具请求/返回、真实 stdout/stderr、产物、任务快照与分项评分。输出目录不会覆盖。

`reproduce-clean` 将代码与可再分发材料复制到新的临时目录，以另一 `python -I -S` 进程运行同一全流程；不带 NIST 源缓存或 site packages。这是干净目录自检，不冒称独立人员审计。实跑记录见 [V03_REPORT.md](V03_REPORT.md)。

## 真实材料与任务

两项独立上游项目，共三份材料：

| 材料 | 真实来源 | 选择与清洗后观测 | 来源组 / split |
| --- | --- | ---: | --- |
| penguins-2007 | Palmer Penguins，344 行原始观测 | 109 | penguins / development |
| penguins-2008 | 同一 Palmer 来源，换年度材料 | 114 | penguins / development |
| portal-1977-1985 | Portal Teaching DB，35,549 行观测 + 54 行物种表 | 8,920 | portal / heldout |

企鹅两个年度不能算两项独立研究。所有同源材料保持在同一 split；导出器拒绝同来源跨组。两项来源均已查看并用于开发，因此 heldout 是留出流程与组织约束，不是预冻结盲测。

每个任务都有数据、lookup 表、config、两个待修复 Python 模块、pipeline、环境清单、说明与许可来源文件。任务要求正确关联物种、选择年度/类群、丢弃缺失或不正测量、保持毫米/克单位，然后按物种拟合含截距 OLS，交付清洗表、质量统计、模型、残差指标和 min/mid/max 预测报告。

本版代码修复范围明确限定为 `JOIN_KEY`、`MASS_DIVISOR`、`DROP_MISSING`、`FIT_MODE` 四个常量及其实际行为。其余可执行 AST 必须与随包脚本一致；允许等价空白/注释，不允许运行任意新增代码。通过校验后，工具确实用隔离 Python 执行这些脚本，而非按标签模拟成功。当前任务不测自由代码合成能力。

评分共 100：清洗观测忠实性 25、质量计数 10、脚本修复 15、各物种 OLS 目标 30、预测报告 10、残差指标一致性 10。评分端用冻结的原始输入另行重算，不导入提交的模块。接受 affine/centered 等价模型和清洗行重排序；伪造指标、错误单位、缺报告或未修复代码不能获得成功。权重为本项目规则，不是赛事统一分数。

## 接真实模型

没有显式执行模型运行器就不请求模型。受控策略全部标记 `scripted_baseline`；首批真实 `gpt-5.4-mini` 实跑已覆盖三份任务，通过 2/3，四次尝试（含一次接口失败）全部保留，详见 [LLM_BASELINE_REPORT.md](LLM_BASELINE_REPORT.md)。本地 mock HTTP 协议测试不计作模型成绩；本批实跑与客户端小增量已通过独立复核。

Key 只从指定环境变量读取，不写进仓库、命令行参数或群消息。魔搭默认读取 `MODELSCOPE_API_TOKEN`；OpenAI-compatible 默认读取 `W2B_API_KEY`。远程端点缺 Key 时在发请求前停止；显式本机服务可无 Key。

先 reset，再使用自己已配置的模型与额度：

```sh
python3 -m w2b reset runs/my-v03/tasks/penguins-2007 runs/my-agent-workspace
python3 -m w2b agent-run runs/my-v03/tasks/penguins-2007 runs/my-agent-workspace runs/my-agent-runs --provider modelscope --model YOUR_MODEL_ID
```

魔搭默认 URL 为 `https://api-inference.modelscope.cn/v1/chat/completions`。其他服务使用 `--provider openai --base-url https://YOUR_HOST/v1 --model YOUR_MODEL_ID --api-key-env YOUR_KEY_VARIABLE`。本地服务可将 base URL 指向 `http://127.0.0.1:PORT/v1`。默认最多 24 回合、48 次工具调用，可通过参数调整。

记录请求模型 ID、服务返回模型名（若有）、服务实际报告的 Token、每次成功 HTTP 请求墙钟、完整多轮工具调用与错误。模型服务身份仍是声明；未报告的用量为 `null`。服务故障、超时、限流等保存失败原因，环境/评分故障用 null 分。隐藏推理/provider reasoning 字段不记录。总执行时间包括工具和归档评分，不当作纯模型延迟。

LLM HTTP 客户端禁止全部自动重定向（包括同源），不向跳转目标发送认证头。3xx 明确记为 null 分环境故障；请直接配置最终服务 URL。使用客户端私有 opener，不改变其他下载器的全局行为。

## 证据、重置与导出

reset 只恢复本工具拥有且匹配任务的工作空间，拒绝无归属目录、符号链接与路径重叠。归档放在工作空间之外。工具拒绝父目录穿越；只能在两份声明的脚本中作允许的源替换。脚本进程不继承模型凭证环境。

导出前强制验证起始完整身份、每条事件的角色/后端/模型一致性、工具配对、完整末尾 metrics、完成态 assistant 响应及重新评分。缺失 run.json 的残缺归档显式拒绝，验证完成前不创建导出。它检测局部修改与矛盾证据，不提供同权限全部记录改写后的来源认证。

```sh
python3 -m w2b export-dataflow runs/my-agent-runs runs/my-agent-dataset
```

成功和失败记录都保留，列包括 raw_content、messages、来源组/split、角色、评分、服务模型名、Token 与计时。仅来源允许再分发、development、声明为 Agent 且成功的运行能标为训练候选；脚本与 heldout 始终不能。观察数据为 CC0，代码片段与工具实现为 Apache-2.0，保留各自许可与归属。

JSONL/FileStorage 接口说明见 [DATAFLOW_COMPAT.md](docs/DATAFLOW_COMPAT.md)。本机未安装官方 DataFlow/pandas，未声称官方完整流水线通过。当前有界工具校验也不是通用 OS 安全沙箱。

## 可再分发包与历史兼容

`release --with-cc0` 白名单包包含代码、测试、来源许可/校验清单、CC0 数据和重新构建的三份任务包；不复制 runs、凭证或 NIST 源材料。解包即可使用 `tasks/任务名` 调用 reset，无需联网取得 NIST。旧 NIST 测试在未提供该可选缓存时明确 skip，不静默伪造通过；本机完整测试与发布包测试分别报告通过/跳过数。

旧的合成仿射流程仍可用 `python3 -m w2b demo NEW_DIR` 运行；[v0.1 指南](docs/V01_GUIDE.md)保留其契约。`v02-demo` 及 `reproduce-clean --suite nist` 仅用于自行具备相应使用权限和本地 NIST 缓存的旧版验证。历史审计和结果不会自动升级为 v0.3 审计结论。
