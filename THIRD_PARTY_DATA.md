# v0.4.0 新增：USGS 地震目录与河流日均流量（U.S. Public Domain）

新增两类独立科学计算场景：USGS NEIC 地震参数（2020/2021/2022 三个年度）与 USGS NWIS 三个河流站点的 2020 年日均流量。连同下文生态任务，合计九份材料、三类场景。独立上游观测项目分组为 `penguins`、`portal`、`usgs-nwis`、`usgs-neic`；同项目所有变体不跨 split。它们不是九项独立研究，也不是九个独立数据提供机构。

原文公共领域声明摘录及例外原文保存于 [USGS_PUBLIC_DOMAIN.txt](materials/geophysical/USGS_PUBLIC_DOMAIN.txt)，来源：[USGS 官方版权 FAQ](https://www.usgs.gov/faqs/are-usgs-reportspublications-copyrighted)。USGS 自行制作的数据可自由使用并应标注 USGS 来源；该声明不覆盖其网站转载的第三方版权材料。本项目不复制图片、标识或第三方地震产品。数据使用标识 `LicenseRef-USGS-Public-Domain`，不把公共领域声明改称 CC0 许可证；代码和派生脚本仍为 Apache-2.0。

NEIC API 的 `contributor=us` 查询仍含其他来源记录，获取脚本只保留 `net`、`locationSource`、`magSource` 三列都为 `us` 的 USGS 观测参数；保存 CSV 选择结果，数值不变。清单同时保留筛选前响应 SHA256、字节数与排除行数；未把原始混合来源响应打进发布包。任务再只用 earthquake/mww 记录拟合描述性累计计数，不作灾害预报或目录完整性断言。

NWIS 来源仅选 agencyCode=USGS、parameterCd=00060、ft3/s 单位的三站日均值。原始 JSON 响应原样保留；任务将 date/value/qualifier/site 字段展开成 CSV，保留数值。仅使用批准标记 A、非负日均流量，按 0.028316846592 换成 m³/s；每日代表 86400 秒，不把日均值误当作点采样做梯形积分，不插补缺失日。分位数采用线性 R7。站点为 `01646500`、`09380000`、`01578310`。

来源为 2026-12-27 获取的固定本地快照，API 上游可能修订；普通构建严格校验以下 SHA256，不联网。显式重新获取会拒绝覆盖已有快照，不能把可变 API 重新下载视作相同字节版本。原始来源与导出任务不含 NIST 数据。

| 文件 | 原始 URL | 快照字节 | SHA256 | 筛除非 USGS 行 |
| --- | --- | ---: | --- | ---: |
| USGS_PUBLIC_DOMAIN.txt | [source](https://www.usgs.gov/faqs/are-usgs-reportspublications-copyrighted) | 1106 | `dc1a964a98a0ce12a840a2d19e51d013ea2ce72b6207ff38882cc5bbdbecf020` | 0 |
| earthquakes-2020.csv | [source](https://earthquake.usgs.gov/fdsnws/event/1/query?format=csv&contributor=us&starttime=2020-01-01&endtime=2020-12-31T23:59:59&minmagnitude=6&orderby=time-asc) | 21826 | `857d19e9071131949368cea7635e67a0ee118312de7b9e00852c052b3dbe8680` | 2 |
| earthquakes-2021.csv | [source](https://earthquake.usgs.gov/fdsnws/event/1/query?format=csv&contributor=us&starttime=2021-01-01&endtime=2021-12-31T23:59:59&minmagnitude=6&orderby=time-asc) | 27453 | `71810c39e6a631386f304650100d4749519cdab4b059901937815a1e412ecc87` | 6 |
| earthquakes-2022.csv | [source](https://earthquake.usgs.gov/fdsnws/event/1/query?format=csv&contributor=us&starttime=2022-01-01&endtime=2022-12-31T23:59:59&minmagnitude=6&orderby=time-asc) | 23349 | `6c670d0deb5efcc1eb7401a694618dbda6478065439eb7b0507725bb04eba600` | 1 |
| river-daily-2020.json | [source](https://waterservices.usgs.gov/nwis/dv/?format=json&sites=01646500,09380000,01578310&startDT=2020-01-01&endDT=2020-12-31&parameterCd=00060&siteStatus=all) | 86866 | `7fd1310156573c20bfbbc5b81ef421d0947759646d75d26d54dade7571432f30` | 0 |

完整机器清单：[sources.json](materials/geophysical/sources.json)。声明文件除所标识的官方原文外，还包含本项目的来源范围说明。

---

# v0.3.0 可再分发材料与许可

新增两项独立上游项目、三份真实观测任务。原始观测与原始说明/许可文件按 CC0-1.0 分发；原创工具、工作区脚本和任务说明采用 Apache-2.0。NIST SRD 140 缓存继续隔离，不进入可再分发包。

## Palmer Penguins（CC0-1.0）

上游：[allisonhorst/palmerpenguins](https://github.com/allisonhorst/palmerpenguins)，固定版本 `8957207b78d6ccd1b4654a9dd9c9041b657478ab`。完整原文许可见 [LICENSE.txt](materials/open/penguins/LICENSE.txt)，[DESCRIPTION](materials/open/penguins/DESCRIPTION)明确声明 `License: CC0`；同时保留 [上游 README](materials/open/penguins/UPSTREAM_README.md)。

归属：Horst AM、Hill AP、Gorman KB；观测由 Kristen Gorman 与 Palmer Station LTER 收集、公开。引用：doi:10.5281/zenodo.3960218。344 行企鹅观测；简化与原始 CSV 是同一批个体，不能算两项独立研究。2007、2008 两个年度任务都属于同一 development 来源组。物种科学名 lookup 从原始 Species 字段提取，不补造观测。

## Portal Project Teaching Database（CC0-1.0）

上游：[weecology/portal-teachingdb](https://github.com/weecology/portal-teachingdb)，固定版本 `132ea3f43e3b6c958f80221329d37e4f7a82f0b7`。完整 CC0 声明见 [LICENSE.txt](materials/open/portal/LICENSE.txt)，数据库范围与引用见 [上游 README](materials/open/portal/UPSTREAM_README.md)。许可使用 CC0 的通用 Work（包括 database）条款；GitHub API 对附有自定义前言的文件返回 NOASSERTION，不替代许可正文。发布者同库 R 数据包 [ratdat DESCRIPTION](https://raw.githubusercontent.com/cran/ratdat/master/DESCRIPTION)也明确声明 `License: CC0`。

归属：Weecology / Portal Project Teaching Database，引用 doi:10.6084/m9.figshare.1314459。保留 35,549 行 surveys 与 54 行 species lookup 原始 CSV 字节。任务选取 1977–1985 年啮齿类观测；整个 Portal 来源组为 heldout。上游已为教学简化真实长期生态观测，本项目不称其为未经整理的野外原始记录。Figshare 元数据接口的 license 字段为空，本项目依据上游完整 CC0 文件与发布者数据包声明，不将空值当作授权。

Portal 字段量纲参照 [Data Carpentry 数据说明](https://datacarpentry.github.io/python-ecology-lesson/02-starting-with-data.html)：hindfoot_length 为毫米，weight 为克；企鹅列名已直接注明 mm/g。这里只链接字段依据，不复制该教学文档到数据包。

## 获取、校验与转换

只读 HTTP 获取固定 commit 的原始文件，完整保留原文许可与说明；`materials/open/retrieve.py` 只在显式执行时获取，普通构建与测试不联网。以下 SHA256 仅用于本轮明确要求的来源校验，未扫描其他目录或 NIST 缓存。

| Source file | Pinned URL | Bytes | SHA256 |
| --- | --- | ---: | --- |
| penguins/penguins.csv | [source](https://raw.githubusercontent.com/allisonhorst/palmerpenguins/8957207b78d6ccd1b4654a9dd9c9041b657478ab/inst/extdata/penguins.csv) | 15241 | `f204db2c753b0937caac3cb35258562c14f073e4bbc76be24b4c51ce22767a93` |
| penguins/penguins_raw.csv | [source](https://raw.githubusercontent.com/allisonhorst/palmerpenguins/8957207b78d6ccd1b4654a9dd9c9041b657478ab/inst/extdata/penguins_raw.csv) | 53098 | `144f623143c9360fd77322a4f86acb06dc198814dbd2669724c63e6457b907bd` |
| penguins/LICENSE.txt | [source](https://raw.githubusercontent.com/allisonhorst/palmerpenguins/8957207b78d6ccd1b4654a9dd9c9041b657478ab/LICENSE.md) | 6966 | `8e2c443dd9aea6fcd6c293dbf66935bd5ef502fc0ca9b466c773cf9316d5e04c` |
| penguins/UPSTREAM_README.md | [source](https://raw.githubusercontent.com/allisonhorst/palmerpenguins/8957207b78d6ccd1b4654a9dd9c9041b657478ab/README.md) | 9675 | `30248c3c8c97d7b2f3a4bc361f9209c64ad9c53f47169eb9fbb5c2d00fe5db92` |
| penguins/DESCRIPTION | [source](https://raw.githubusercontent.com/allisonhorst/palmerpenguins/8957207b78d6ccd1b4654a9dd9c9041b657478ab/DESCRIPTION) | 1454 | `71ffb68cb47285e2ea534da56b2e9af4532148542a063868c38646bd8c990a31` |
| portal/surveys.csv | [source](https://raw.githubusercontent.com/weecology/portal-teachingdb/132ea3f43e3b6c958f80221329d37e4f7a82f0b7/surveys.csv) | 1021588 | `7b5baeca24912638c595999929bd4d3f76dfd052099986f86406a1ca6d1076f2` |
| portal/species.csv | [source](https://raw.githubusercontent.com/weecology/portal-teachingdb/132ea3f43e3b6c958f80221329d37e4f7a82f0b7/species.csv) | 1605 | `d47ba851e60683fe6c4da8041476a606ab1b4dfd6eba1026e86e447cc2b65633` |
| portal/LICENSE.txt | [source](https://raw.githubusercontent.com/weecology/portal-teachingdb/132ea3f43e3b6c958f80221329d37e4f7a82f0b7/LICENSE) | 6765 | `6310324fdf37a8d3849f68f4085e838e2e7725dd650aa8450082946b16182ec8` |
| portal/UPSTREAM_README.md | [source](https://raw.githubusercontent.com/weecology/portal-teachingdb/132ea3f43e3b6c958f80221329d37e4f7a82f0b7/README.md) | 985 | `600d03dba4c634d0bc94674a108fa6bef8ead01b9ef17e3174416e6a50b2f7a9` |

机器清单：[sources.json](materials/open/sources.json)。每个任务同时携带原文许可和 provenance/source.json。构建校验来源 SHA256、许可与文件白名单，不一致即拒绝。原始 CSV 不添加伪造缺失值或额外噪声；清洗结果与四个脚本修复常量是本项目派生工作。

发布包包含三份任务及上游数据/许可，排除运行目录、凭证、NIST 原始数据与其他项目。两个来源都已查看并用于开发自检，来源级 split 是组织与留出流程验证，不能作为预冻结盲测成绩。

---

# 历史：NIST SRD 140（继续仅本地使用，不再分发）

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
