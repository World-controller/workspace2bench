# NIST SRD 140：来源、许可与分发处理

2026-12-27 修正：旧版将 StRD 标成 NonSRD 的判断错误，现撤回。NIST [StRD 官方首页](https://www.itl.nist.gov/div898/strd/)明确将该集合列为 **NIST Standard Reference Database 140**；不能仅凭研究者为 NIST 员工，就套用非 SRD 的再分发许可。

[NIST 统一许可页](https://www.nist.gov/open/license)将 SRD 与其他数据分开说明；[SRD 条款](https://shop.nist.gov/apex/ccrz__CCPage?pageKey=SRDTC)保留数据库编纂权利，未自动授予一般再分发权。公开可读和免费访问不等于可随本项目再分发。上述通用条款是否全部适用于免费在线 SRD 140、原始观测及认证值各自权利范围，尚无本项目获得的专项确认；因此**不宣称已取得开放再分发许可**，也不宣称已认定每个单独数值均受版权保护。

元数据采用本地状态标识 `LicenseRef-NIST-SRD140-Permission-Unverified`，`redistribution_allowed: false`；它不是 NIST 颁发的许可证名称。原创代码与工作空间适配仍采用 [Apache-2.0](LICENSE)，不覆盖第三方材料。

## 两份材料的来源

- [Misra1a.dat](https://www.itl.nist.gov/div898/strd/nls/data/LINKS/DATA/Misra1a.dat)：Misra, D., NIST (1978), Dental Research Monomolecular Adsorption Study。14 条真实观测，volume 对 pressure；原文未给出明确单位。
- [Bennett5.dat](https://www.itl.nist.gov/div898/strd/nls/data/LINKS/DATA/Bennett5.dat)：Bennett, L., L. Swartzendruber, and H. Brown, NIST (1994), Superconductivity Magnetization Modeling。154 条真实观测，magnetism 对 log(time in minutes)；磁化量单位未明示。

此前公开只读获取的源文件保留为本地缓存。生成器将 `y,x` 数值区重排成 `x,y` CSV，不改观测值；公开起点用于拟合，认证参数与 SSE 用于本地评分。所有转换、模型族、分组、输出协议和评分权重有来源/修改声明。

## 改为代码与数据分离

- **代码发布包不带数据**：`python3 -m w2b.release dist/workspace2bench-0.2.1-code.zip` 按明确白名单打包，只包含代码、说明、测试及原创合成夹具。排除 NIST `source.dat`、复制出的任务/工作空间、所有运行归档和导出轨迹。
- `.gitignore` 同时排除本地 NIST 源缓存、`runs/` 与 `dist/`。不要把整个工作目录上传；正式发布使用白名单代码包。
- `export-dataflow` 仍可生成本地评测记录，但 Card 明确不是开放许可 NIST 数据集；这些记录含观测与任务副本，不随代码公开。受限来源的记录不能标作可发布的 Agent 训练候选。
- 旧版源缓存、任务副本、轨迹和旧 Card 仅留作本地历史证据，不重写，也不进入代码包。旧 NonSRD 标签不再代表当前判断。

## 用户自行获取与校验

先阅读上述官方条款。具备相应使用权限后，可显式执行：

```sh
python3 -m w2b.acquire_nist
```

该命令只读请求上面两条官方公开文件 URL，验证 NIST 文件头、数据集名称、14/154 行有限数值、认证参数区和正 SSE，再写入本地忽略的 `materials/nist/*/source.dat`。不会在普通测试或运行中自动联网；不会覆盖已有缓存。HTTP 拒绝、登录或非数据页面均停止，不绕过、不换镜像。

如官方下载不支持脚本请求，可在用户已有合法取得的文件中离线导入；目录需含 `Misra1a.dat` 与 `Bennett5.dat`：

```sh
python3 -m w2b.acquire_nist /path/to/official-downloads
```

脚本不授予 NIST 数据使用或再分发权。本轮没有向 NIST 发信、申请许可、接受付费条款或付款。若后续要公开实际观测或轨迹，须先取得适用许可，或更换明确可再分发的数据来源。
