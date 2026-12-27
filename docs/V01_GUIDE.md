# v0.1 合成材料与单进程参考流程

保留的兼容入口；历史结果见 ../MVP_RESULTS.md。

## 快速复现

需要 Python **3.9+**，不需要安装依赖。进入本目录：

```sh
python3 -m unittest discover -s tests -v
python3 -m w2b demo runs/my-first-demo
```

`demo` 要求输出目录不存在：分别构建两个任务、各 reset 两次、执行参考流程、运行各 7 个校准用例并导出记录。结果在 `runs/my-first-demo/summary.json`；已有目录不会被覆盖。若只想重新开始同一个任务，使用 `reset`，而不是删除历史运行记录。

分步执行：

```sh
python3 -m w2b build materials/temperature runs/manual/tasks/temperature
python3 -m w2b reset runs/manual/tasks/temperature runs/manual/workspaces/temperature
python3 -m w2b run runs/manual/tasks/temperature runs/manual/workspaces/temperature runs/manual/runs --role reference --command python3 -m w2b.reference
python3 -m w2b calibrate runs/manual/tasks/temperature materials/temperature/calibration.json runs/manual/calibration
python3 -m w2b export runs/manual/runs runs/manual/trajectories.jsonl
```

将 `materials/temperature` 换为 `materials/force`、任务与工作空间换成新路径，即可通过同一套工具完成换材料验证，无需修改代码。数据本身可离线重建：

```sh
python3 materials/generate.py runs/regenerated-materials
```

生成方法、固定种子、量纲、参数、噪声与切分均有说明。生成脚本复现的是合成 CSV，不是模拟真实采集 provenance。

## 任务与产物契约

`build` 接收包含 `material.json`、`train.csv`、`validation.csv` 的材料目录。CSV 为 `x,y`，必须有有限数值和至少两个不同的 x；训练与验证的 x 不重合。材料必须说明来源和许可，评分规则明确斜率物理范围与验证 RMSE 容差。

任务包结构：

```text
task.json                       # 任务、工具版本、来源、量纲、评分规则
initial/TASK.md                 # 任务说明与允许的产物格式
initial/input/train.csv         # 初始可见观测
initial/solution.py             # 待完成的求解入口
evaluation/validation.csv       # 不复制进初始工作空间的验证材料
```

`reset` 只清理带本工具且匹配任务的 `.w2b-owner.json` 的工作空间，拒绝无归属目录、跨任务重置、与任务包重叠的目录以及管理树内的符号链接。它恢复初始文件，移除工作空间内的临时产物；独立的运行归档不受 reset 影响。首次使用必须指定一个不存在的工作空间目录。`run` 在清理旧产物、创建归档前检查路径：归档根不能等于任务包 / workspace，或位于其中；安全的同父目录布局仍然允许。

运行程序读取 `input/train.csv`，写 `output/model.json`。接受下面三种等价的模型表达，不要求输出与参考脚本字节相同：

```json
{"kind":"affine","slope":0.02,"intercept":0.5}
```

```json
{"kind":"centered","slope":0.02,"x0":25,"y0":1.0}
```

```json
{"kind":"polynomial","coefficients":[0.5,0.02,0,0]}
```

多项式按常数项、一次项、二次项顺序给出，允许尾部零项；高阶非零项不属于本题允许的模型族。等价表达先归一化再评分，不执行产物中的代码或字符串表达式。

评分总分 100：模型结构及有限数值 20，斜率符合物理范围 20，4 条验证观测的 RMSE 在阈值内 60。全部检查通过才判成功；合法模型但偏置错误可得 40 分，斜率符号错误可得 20 分；格式错误为 0 分。温度 RMSE 阈值 0.003 V，力阈值 0.025 mV，写在对应材料中，属于本 MVP 自定规则，不是赛事统一分数。

## 轨迹、故障和导出

每次 `run` 创建独立 run ID，保存 `run.json`、`trace.jsonl`、实际 stdout/stderr、产物副本、`grade.json` 及评分用任务快照。轨迹如实记录一次进程工具调用及返回、分项评分、起止时间，**不凭空补写内部推理或细粒度工具调用**。

- `success`：全部分项检查通过。
- `agent_error`：解答/格式不正确、未交产物、求解进程非零退出或超过时间预算。对于 `reference` 角色，它同样表示参考求解流程失败，不代表测到了真实 Agent。
- `environment_error`：初始数据缺失/损坏、程序不存在、验证材料不可读等。
- `scoring_fault`：任务或评分配置无效。

后两类不打 0 分，而记录 `score: null`。CLI 返回值为 0 成功、1 解答失败/校准不符、2 环境或评分故障。重跑先删除旧产物，避免程序没有产出时误用上次答案。

真实 Agent 可经 `run` 的 `--command` 接入，选择 `--role agent --model-id 实际模型版本`；自编无模型程序应标 `scripted_baseline`，解析参考流程标 `reference`。`model_id` 是调用者声明，工具不自动验证外部服务身份或统计 Token；未测用量记录 `null`。命令行参数会进入轨迹，密钥应放环境变量，不放命令行。

`export` 保留有完整一致证据的成功和失败记录及角色。它核对 run / grade / trace 的任务、运行 ID、元数据、事件顺序、返回结果与 stdout/stderr；对每条声称成功的记录，使用归档任务快照和产物重新评分，要求分项证据一致。证据缺失或矛盾时拒绝整次导出，不写入部分数据集。

仅声明为 Agent 且通过上述验证的成功记录标 `agent_training_eligible: true`；参考运行即使满分，也不会被包装为 Agent 训练数据。`agent` 角色与模型 ID 仍是调用者声明，不等于验证了模型服务身份。此校验用于发现误改、不完整归档及相互矛盾的证据，不提供针对同权限进程全面改写证据的防篡改保证。导出适合原型联调，尚未接入 DataFlow 官方 schema。

计时是 `run` 的进程执行、产物归档与评分阶段墙钟，排除前面的 build、reset、初始任务快照复制；不是模型推理延迟或完整数据构建耗时。

## 当前边界与审计入口

本工具使用普通子进程，**不是 OS 安全沙箱**。验证数据不进入初始 workspace 是任务组织隔离，不足以阻止同用户进程读取宿主文件。正式对抗评测需要另加容器/权限隔离与评测端控制；当前结果不宣称防泄漏验收通过。

两套材料属于同一仿射模型族，验证了材料、量纲、范围与噪声替换后的同流程运行，不代表跨领域泛化。独立审计可从 `tests/test_workflow.py`、`w2b/core.py`、`materials/*/calibration.json` 和 [MVP_RESULTS.md](../MVP_RESULTS.md) 链接的原始结果开始。
