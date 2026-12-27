# v0.4.0：九份跨场景科学工作空间（候审）

> 后续进展：本报告保留九任务工程基础阶段“新增模型调用0”的当时记录；随后经授权完成18次双模型实跑，结果见 [V04_LLM_COMPARISON_REPORT.md](V04_LLM_COMPARISON_REPORT.md)。两阶段数量不混算。

日期：2026-12-27。核心环境 macOS / Python 3.9.6 / 标准库；官方 DataFlow 接通另用独立 Python 3.11.15 环境。**本轮九任务、三场景、102 评分校准与干净目录复现已跑通；新增真实 LLM 请求为 0，未推送仓库，待独立审计。**

## 交付与材料

从已审 v0.3.1 的三份生态任务扩为九份。新增两个真正不同的计算流程：河流日均流量清洗/单位换算/积分/分位数，以及地震目录筛选/累计阈值计数/频度拟合。场景脚本、任务定义、工具、评分器与受控策略为原创；观测值来自公开研究/政府观测。

| 场景 / 材料 | 初始观测行 | 选中行 | 分组 / split |
| --- | ---: | ---: | --- |
| penguins-2007 | 344 | 109 | penguins / development |
| penguins-2008 | 344 | 114 | penguins / development |
| portal-1977-1985 | 35,549 | 8,920 | portal / heldout |
| river-01646500-2020 | 1,098 | 366 | usgs-nwis / development |
| river-09380000-2020 | 1,098 | 366 | usgs-nwis / development |
| river-01578310-2020 | 1,098 | 366 | usgs-nwis / development |
| earthquake-2020 | 119 | 118 | usgs-neic / heldout |
| earthquake-2021 | 151 | 142 | usgs-neic / heldout |
| earthquake-2022 | 126 | 123 | usgs-neic / heldout |

河流初始 CSV 包含三个站点各 366 日，工作区配置选定一个站点；不是三个独立来源数据库。地震各年度快照先剔除非 USGS 制作者记录，再在任务中筛选 earthquake/mww，因此“初始”和“选中”行数不同。九份材料、三类场景、四个上游观测项目分组；不宣传为九项独立研究。所有同项目变体不跨 split，均在开发时可见，不称预冻结盲测。

### 来源与许可

生态来源保留原 CC0-1.0。新增 USGS 数值观测采用官方美国公共领域声明，保留原文、例外说明、来源 URL 与 SHA256 于 [THIRD_PARTY_DATA.md](THIRD_PARTY_DATA.md)、[机器清单](materials/geophysical/sources.json)和 [USGS 原文声明摘录](materials/geophysical/USGS_PUBLIC_DOMAIN.txt)。依据 [USGS 官方 FAQ](https://www.usgs.gov/faqs/are-usgs-reportspublications-copyrighted)，仅使用 USGS 制作的数据，不将其转载的第三方产品套用公共领域结论。

地震 `contributor=us` 响应仍混有其他来源。获取脚本只保留 net/locationSource/magSource 都为 us 的行；2020/2021/2022 分别排除 2/6/1 行。清单同时记录筛选前响应 SHA256/字节数及筛选后文件 SHA256；原始混合响应不随包分发。NWIS 原始 JSON 仅含 agencyCode=USGS、parameterCd=00060、ft3/s 的三站日均值，原始 JSON 字节保留，任务仅展开对应字段，不改观测数值。

这是 2026-12-27 固定本地快照；API 本身可修订，重新下载不保证相同字节。正常构建严格核对固定来源校验和，未自动联网。USGS 声明使用 `LicenseRef-USGS-Public-Domain` 标识，不改称 CC0。原始 NIST SRD 140 数据和轨迹继续物理隔离、未进入发布包。

## 真实多文件执行与评分

沿用 build→owned reset→工具 Harness→独立 grade→验证导出的生命周期，新增 workspace_format=4。每场景含 config、观测 CSV、两个待修复源文件、pipeline、环境清单、来源许可与说明。

- 河流：批准标记 A 与站点/年度筛选，ft3/s→m³/s，按日均值乘 86400 秒汇总体积，线性 R7 分位数、峰值日期与月度体积报告。日均值不是点采样，不用梯形积分，不插补缺失日；独立小样本金标准与闰年二月 29 日用例覆盖这些约束。
- 地震：USGS 生产者限制、earthquake/mww 筛选，N(M≥threshold) 累计计数与 log10 频度 OLS。拟合仅描述快照，不估计地震风险或断言目录完备性。
- 源修复仅限声明的字面量；其他 AST 固定，按 Python 实际编码规则解析。额外 Python 模块、package initializer、根部编译模块与符号链接拒绝；执行前清理字节码缓存，以 `-I -S -B` 运行，子进程不继承模型凭证环境。不是通用 OS 沙箱，不测任意代码合成，也不声称自动转换了任意第三方科研工程。

评分从冻结输入独立重算，不导入提交模块。新增场景满分 100：schema 20、清洗数据忠实性 30、质量计数 10、声明代码修复 15、数值模型 15、报告与指标 10。接受河流模型的等价 cfs 单位表达、地震 centered_log10 表达、输出行重排；峰值日期按无关次序比较。重复行、数值伪造、布尔计数、错误单位、缺报告、未修复源码、非有限值/深层异常 JSON 均有反例校准或回归，不能成功。

所有模式开始前重复 reset 并逐文件比较整个初始工作区，不能只清理 output。环境缺失/评分故障与 Agent 错误分开归因；发生路径策略违规，即使后来产物正确，也维持失败标签。

## 实跑结果与证据

正式本轮主运行：[`runs/v04-verified/summary.json`](runs/v04-verified/summary.json)。

- **9 个任务 × 5 种受控模式 = 45 次**：27 success、18 预设 agent_error，均为 scripted_baseline，模型 ID/Token 未测，训练候选 0。correct / equivalent / recover_tool_error 成功，wrong_model / path_escape 失败。
- 新场景 recover_tool_error 真实读取不存在文件，收到普通工具错误后修复/继续；生态旧模式则真实执行未修复 pipeline 后恢复。不把两者都叙述成“脚本运行错误”，也未补写虚构错误。
- **102/102 评分校准符合预期**：生态三任务各 10，新六任务各 12。每套含正例、合理替代表示/行序和典型错误/作弊例；详见同目录 calibration/*/summary.json。
- 干净临时目录、独立隔离解释器、无 NIST 缓存、无 site packages，重复九任务/45 次执行/102 校准通过；[`runs/v04-clean-final/reproduction.json`](runs/v04-clean-final/reproduction.json)。这是同一执行者自检，尚待独立审计，不冒称另一人员实验。
- 两种受控策略 reference/fault 各九任务、重复两次，共 **36 次**，分别 18/18 与 0/18；完整覆盖且保留失败。两组 Token 均未测，分别 18 个未知值，不能把 reported_tokens=0 解释为消耗为 0。[比较结果](runs/v04-comparison/summary.json)。这是评测框架验证，不是真实双模型成绩，也不是 36 个独立任务。

历史 v0.3.1 四次真实 gpt-5.4-mini 尝试保持原样，不计为新增六任务的模型结果；本轮没有再读 CC Switch 凭证，也没有请求付费/免费 LLM 服务。协议回归中的 loopback/mock 请求也不算模型运行。

## DataFlow：从格式兼容推进到真实 Storage/算子接通

在独立环境使用真正的 `open-dataflow==1.0.13` / pandas 2.3.3 / numpy 1.26.4；未修改/伪造其模块。

1. 历史四次真实归档先由本项目验证器重验并导出，再通过官方 FileStorage.read→本项目 VerifiedTrajectoryFilter→官方 FileStorage.write，最终只输出唯一训练候选 `a8a1ec7e9a734aed91ae6ff62b2efa64`，Token 14508 仍为整数。其余失败与 heldout 成功不进入候选。[接通记录](runs/v04-dataflow-official-final/integration.json)。
2. 新九任务 45 条受控记录同样通过官方读/过滤/写入，训练候选为 0。[接通记录](runs/v04-dataflow-official-nine/integration.json)。
3. 首轮发现 pandas 将可空 Token 整数提升为 float/NaN，已补 null/整数规范化与 nullable Int64 写出，并加入回归；失败首次导出/日志保留在本地 `runs/v04-dataflow-official-first/` 与主运行 evidence/。

这验证官方文件 Storage 与本项目原创确定性算子的组合，没有运行上游全部算子或 LLMServing。完整接口、固定最小依赖和复现方法见 [DATAFLOW_COMPAT.md](docs/DATAFLOW_COMPAT.md)；最小依赖集合不代表完整上游功能依赖安装。

多模型比较框架支持 OpenAI-compatible 与魔搭、每任务 1–2 次、≤20 回合/48 工具调用的计划；网络配置默认在读 Key 或创建输出前拒绝，只有显式 --allow-network 才可发模型请求。每次重新 reset，环境/配置失败保留在覆盖与通过率分母，HTTP 成功/失败用量和耗时分别处理。配置不保存 Key 值，不把相同声明预算当作隐藏算力/服务延迟等成本。本轮尚无 Qwen 或第二真实模型的 v0.4 成绩。

## 测试、可再分发包与范围

最终测试与拆包结果见文末执行记录。代码/数据包只包含明确白名单代码、原文许可/固定来源清单、CC0/USGS 数据与九份重新构建任务；不复制 runs、密钥、本地配置、NIST 原始数据或其他项目。包内保留旧 NIST 可选兼容接口/说明，缺少可选缓存的测试明确 skip，不把 skip 算通过。

本次代码/任务 ZIP 不附历史真实 LLM 归档；旧四条已审公开轨迹继续保留在已上线 v0.3.1 仓库。当前线上版本未被本轮开发覆盖。

复现命令：

```sh
python3 -m unittest discover -s tests -v
python3 -m w2b v04-demo NEW_RESULTS
python3 -m w2b reproduce-clean NEW_CLEAN --suite v04
python3 -m w2b.release --with-v04 NEW_PACKAGE.zip
python3 -m w2b compare-models PLAN.json NEW_COMPARISON
```

审计入口：w2b/geophysical.py、geophysical_tools.py、templates_v04/、v04.py、benchmark.py、dataflow_pipeline.py、core/harness 的 format=4 接口、release.package_v04、tests/test_v04.py，以及 THIRD_PARTY_DATA.md 与新增来源清单。


## 最终执行记录

- 工作区：**167 项测试通过、0 skip、0 失败**，37.341 秒；[日志](runs/v04-verified/evidence/full-tests-final.txt)。
- 独立解包目录：发现 167 项，**131 通过、36 项可选 NIST 兼容测试明确 skip、0 失败**，33.555 秒；[日志](runs/v04-verified/evidence/package-tests-final.txt)。没有将 skip 计为通过。
- 最终代码再验证主运行 45 份及比较框架 36 份归档，全部通过既有完整事件/身份/终态检查与复评分；这是两套明确分开的受控验证，不能合并为 81 个独立科学任务或真实模型尝试。
- 最终代码干净目录重跑九任务、45 受控执行、102 校准通过，无 NIST 原始缓存、无 site packages；[最终复现记录](runs/v04-clean-final/reproduction.json)。
- 最终白名单包：[workspace2bench-0.4.0.zip](dist/workspace2bench-0.4.0.zip)，**167 个文件、9 个任务包、3 个场景**；与已拆包测试的候选包相比，仅此报告的执行记录文字更新，代码/数据/测试/任务包逐字节一致。
- 路径白名单与通用长凭证/已知私人联系信息模式扫描 0 匹配，无 runs、NIST source.dat、CC Switch 配置、编译缓存或其他项目；未读取凭证库。该扫描不冒称任意未知秘密检测器。检查结果见 [v04-final-package-scan.json](dist/v04-final-package-scan.json)。

本轮全程未使用 Chrome，未请求任何 LLM 服务，未更新 GitHub/魔搭线上仓库。交总统筹师安排独立审计，再决定后续真实模型扩量或发布。
