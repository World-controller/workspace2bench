# NIST SRD 140 本地材料入口

Misra1a（14 行）和 Bennett5（154 行）属于 NIST Standard Reference Database 140。旧 NonSRD 分类已撤回；来源与当前权限状态见 [THIRD_PARTY_DATA.md](../../THIRD_PARTY_DATA.md)。

代码发布包不带源观测。阅读官方条款并确认相应使用权限后，显式获取或离线导入：

```sh
python3 -m w2b.acquire_nist
# 或：python3 -m w2b.acquire_nist /path/to/official-downloads
```

本地源缓存为 `misra1a/source.dat` 与 `bennett5/source.dat`，已排除在发布白名单和 Git 默认跟踪之外。普通运行不会自动联网。

```python
from w2b.science import prepare_nist
prepare_nist("runs/new-materials")
```

目标目录须不存在。生成的观测副本、任务、认证值和轨迹仅作本地评测，不随 Apache-2.0 代码公开分发。
