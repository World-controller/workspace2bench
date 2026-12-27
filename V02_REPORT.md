# v0.2.1 审计修复与实跑报告

日期：2026-12-27。macOS / Python 3.9.6，标准库。按 [AUDIT_V02.md](AUDIT_V02.md) 修复两项 P1、一项 P2，开发自检完成，**待独立复审**。本轮不把开发自检称作审计通过。

## 当前结果

- **105 项全量测试通过**，6.059 秒；[日志](runs/v021-final/tests.txt)。其中包含 15 项新审计回归，不能另加成 120 项。
- `python3 audit_v02_checks.py` 单独执行 **15/15 通过**；[日志](runs/v021-final/audit-regressions.txt)。原反例已改成正式拒绝断言，原始漏洞过程保留在审计报告中。
- 两套真实观测共 **10 次受控执行**：4 次 success、6 次预设 agent_error；[完整汇总](runs/v021-final/summary.json)。
- 每套 8 个校准用例，共 **16/16 符合预期**；[Misra1a](runs/v021-final/calibration/misra1a/summary.json)、[Bennett5](runs/v021-final/calibration/bennett5/summary.json)。
- 干净临时目录，以 `python -I -S` 禁用 site packages 后重新完成 2 任务 / 10 执行 / 16 校准；[复现记录](runs/v021-clean-final/reproduction.json)、[完整结果](runs/v021-clean-final/results/summary.json)。这是同一执行者的另一进程自检，未冒称第三方独立复现。
- **真实 LLM 运行仍为 0**。10 条实跑全部 `scripted_baseline`，模型标识与 Token 为 `null`，可发布训练候选为 0。HTTP 测试仅请求 loopback mock；下载器测试使用 mock HTTP 或已有材料的离线导入。

主运行和干净目录自检是同一案例集的两次复现，不合并宣传为 20 个独立评测样本。

## P1-1：身份键删除与脚本改标

原问题：仅遍历 `run_start.metadata` 已有键，删除 role/backend/model_id 后可避开身份比较，将末尾脚本身份改成 Agent。

现实现：

1. 起始 schema 必须具有完整、明确的键集合：schema_version、tool_version、run_id、task_id、execution、role、backend、model_id、task_snapshot、limits。检查字段类型、非空标识与正整数预算。
2. 角色与后端固定匹配：`scripted_baseline → scripted_policy + model_id:null`；`agent → openai_compatible_http + 非空 model_id`。完整起始字段逐项与结束记录比较。
3. **每条事件**均记录角色、后端和模型身份，验证器要求与归档身份完全一致。不能靠只改起点与末尾、删除中间身份或更改某个模型回合的身份绕过。
4. 末尾 metrics 必须完整，计数为非负整数；逐步回放核对会话、模型回合、工具调用、Token 和预算。正常完成的成功与失败产物仍重新评分。

正式回归覆盖：原脚本改标复现器；每个起始字段分别删除和三身份键同时删除；每个末尾 metric 删除；每条事件逐一删除/修改身份；只改起点与末尾；非法字段类型和预算。所有反例都要求 verify 拒绝，且通用/DataFlow 导出均不创建文件或目录。

这是对残缺、局部改写和相互矛盾记录的检测；没有引入签名或宣称可认证拥有全部本地写权限的执行者。模型标识仍是调用配置及服务响应的声明。

## P2：必须有最终 assistant 完成回合

`completed` 必须存在最后一条无工具调用的 assistant 响应。该回合须有配对的 model_call/model_result，回合序号、完整消息、调用计数和预算一致。模型已经结束后不得继续追加调用。

原“删除最后一对模型事件，删掉 messages 最后 assistant，并同步减计数”反例现被拒绝。将完成消息改成 user 同样被拒绝。预算耗尽与环境中断保留真实终止状态，不强行要求它们有完成消息；有效中断轨迹仍可通过证据验证。

## P1-2：SRD 140 归类与分发方式

**旧版 NonSRD 分类错误，现撤回。** [NIST 官方 StRD 首页](https://www.itl.nist.gov/div898/strd/)明确列为 Standard Reference Database 140。[统一许可页](https://www.nist.gov/open/license)区分 SRD 与其他数据，[SRD 条款](https://shop.nist.gov/apex/ccrz__CCPage?pageKey=SRDTC)未自动授予一般再分发权。本项目未取得具体材料的开放再分发确认，不能继续以“员工研究”为依据宣称可再分发。

采用用户授权的“代码与数据分离、提供下载/校验脚本”方案：

- 当前任务元数据改成 `LicenseRef-NIST-SRD140-Permission-Unverified`，`redistribution_allowed:false`；这是本地状态标识，不是自创的开放许可证。
- [THIRD_PARTY_DATA.md](THIRD_PARTY_DATA.md)列明官方依据、未确认范围、现有本地缓存与发布约束。
- `w2b/acquire_nist.py` 仅在显式执行时读取两条官方 URL，或离线导入用户合法取得的官方下载文件；检查文件头、数据集名、14/154 行有限观测、认证参数区和正 SSE。两份均验证后才写入缓存，不覆盖已有缓存。HTTP 拒绝/非数据页面停止，不绕过，也不自动换镜像。脚本不授予使用或再分发权。
- `w2b/release.py` 以白名单产生 **纯代码发布包**，只含原创代码、说明、测试、原创合成夹具和下载工具；NIST 源数据、任务/工作空间副本、所有运行和轨迹均排除。
- `.gitignore` 排除 NIST 原始缓存、runs 和 dist。当前目录没有 Git 仓库；本轮未初始化或推送仓库。
- DataFlow Card 明确导出仅供本地评测，不能随代码公开；通用与 DataFlow 导出不把受限来源标作可发布训练候选。

相关回归检查官方 URL 选择、离线导入、非数据响应拒绝、第二份数据无效时不写部分缓存、修正后的元数据/Card，以及发布 ZIP 中不存在 NIST 源文件、任务副本或轨迹。

原有本地数据和 v0.2.0 历史结果保留作证据，不重写、不进入发布包。旧 Card 中的 NonSRD 标记已失效。当前代码验证器会拒绝缺少每条事件身份锚点的旧多步归档，不静默补字段冒充来源已验证。

代码与原创适配仍为 Apache-2.0；**没有声称已取得 NIST 数据开放许可**。也未发信询问、申请许可、接受付费条款或付款。

## 两套材料与受控运行

本地继续使用 NIST Misra1a（1978 吸附研究，14 条观测）和 Bennett5（1994 超导磁化研究，154 条观测）。工作空间、求解器、工具与评分为原创适配，不是两个第三方完整工程的迁移。

两套材料均走相同流程：构建任务 → 完整工作空间双 reset 与字节比较 → 多步工具调用 → 保存产物 → 评分 → 归档验证 → 按来源组导出。来源研究级分组为 development/heldout；两套都用于开发自检，不能称为预冻结盲测。

每套运行结果一致：

| 策略 | 结果 / 分数 | 工具调用 | 策略回合 |
| --- | --- | --- | --- |
| correct | success / 100 | 6 | 7 |
| recover_tool_error | success / 100 | 7 | 8 |
| wrong_model | agent_error / 60 | 6 | 7 |
| missing_report | agent_error / 80 | 5 | 6 |
| path_escape | agent_error / 0 | 7 | 8 |

策略回合保存在 `model_calls` 字段中；角色明确为脚本，因此不是 LLM 调用次数。普通工具错误允许后续恢复，越界即使最后产物正确也不能获成功标签。

每套 8 个校准包括：正确解、等价参数表达、错误尺度、查表模型、布尔数字、缺报告、伪造报告与非有限值。模型结构、物理范围、观测 SSE、指定点报告分别计分，全部通过才判成功。拟合工具不读取认证答案，只用观测、模型族及公开起点。

## DataFlow 与模型接口边界

[本地导出汇总](runs/v021-final/dataflow/summary.json)为 10 条，development/heldout 各 5 条，训练候选为 0；[本地 Dataset Card](runs/v021-final/dataflow/README.md)明确不能公开这些含观测的轨迹。

JSONL/FileStorage 接口依据与可选读取入口见 [DATAFLOW_COMPAT.md](docs/DATAFLOW_COMPAT.md)。官方 DataFlow/pandas 未安装，未声称官方完整流水线通过。标准 HTTP 工具调用适配已有协议单测，没有真实模型能力成绩。

## 复审与发布入口

```sh
python3 -m unittest discover -s tests -v
python3 audit_v02_checks.py
python3 -m w2b v02-demo runs/reviewer-v021
python3 -m w2b reproduce-clean runs/reviewer-v021-clean
python3 -m w2b.release dist/workspace2bench-0.2.1-code.zip
```

输出目录/ZIP 须不存在。本机已有源缓存，不需联网；新代码包应先按材料说明自行取得文件。发布包只是本地生成，未上传 GitHub 或魔搭。完整归档仍在本地 runs 中，供审计者复验，不属于可公开附件。

待独立审计者确认三项问题关闭；真实 LLM 轨迹、官方 DataFlow 全链路和更大规模工程迁移继续保持未验证状态。
