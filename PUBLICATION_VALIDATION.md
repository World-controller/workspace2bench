# v0.3.1 发布前验证（2026-12-27）

发布内容：Apache-2.0 原创代码、两个 CC0 上游来源、三份任务、四次真实模型尝试及完整 DataFlow JSONL。代码与真实轨迹已分别通过独立复审。

- 从新 ZIP 解包后发现 142 项单元测试：106 通过、36 项可选 NIST 测试明确跳过、0 失败（Python 3.9.6）。本地带可选缓存的完整套件为 142 项通过；不把跳过算通过。
- 解包目录重新验证四份真实归档并导出，JSONL 与随包版本逐字节一致；任务通过 2/3、尝试通过 2/4、训练候选仅 1 条。
- 干净临时目录、独立隔离解释器重跑三任务、15 次受控脚本与 30 校准，均符合预期；该复现不调用模型，不新增真实 LLM 样本。
- 对全部待发布负载核查已授权密钥原字节、URL 编码、Base64、长 Key 形态及已知私人联系方式：0 匹配；生产轨迹与数据的内网 URL 标记为 0。源码回归测试和 README 的 localhost/loopback 示例仅作本地测试用。
- 不含 NIST 原始数据或轨迹、CC Switch 驱动/配置、私人联系方式与其他项目内容。保留源码中可选兼容接口及许可说明，不代表附带 NIST 数据。

真实基线见 [LLM_BASELINE_REPORT.md](LLM_BASELINE_REPORT.md)，工程阶段记录见 [V03_REPORT.md](V03_REPORT.md)。双平台镜像：[GitHub](https://github.com/World-controller/workspace2bench) / [魔搭](https://modelscope.cn/datasets/GoAndRun/workspace2bench)。
