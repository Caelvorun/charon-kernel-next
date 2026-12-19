# 分层构建缓存量化与配置补齐审计（6.18.68）

## 1. 配置补齐选择性回迁
- **来源**：从 `integration/ak3-61868-capability-gaps` **仅选择性回迁单个提交 `fcd9517`**（`tools/charon_capability_gaps.sh`），**严禁整分支合并**。
- **保留基线**：`PRESERVE` 集合包含 `CFI`、`MODVERSIONS`、`GENDWARFKSYMS`、`MODULE_SIG`、`SECURITY_SELINUX`、`BPF_UNPRIV_DEFAULT_OFF`、`NOMOUNT`、`FGETPRIORITY`、`SCHED_CLASS_EXT`、`DEBUG_INFO_BTF`、`TMPFS_XATTR`、`TMPFS_POSIX_ACL` 等，并显式禁止 `DEVTMPFS_MOUNT` 自动挂载。
- **离线验证**：`tools/test_capability_gaps.py` 校验 `bash -n` 及关键保留项未关闭硬化。

## 2. 缓存冷/热对比状态（`research/ci-cache-61868`）
已验证运行记录（来源：GitHub Actions API）：
| 运行 | 分支 / 结论 | 起始 → 结束（总耗时） | `Save pristine small sources` | 备注 |
| --- | --- | --- | --- | --- |
| Run `50112036229` | `research/ci-cache-61868` / `success` | `2026-12-17T17:18:36Z` → `20:00:07Z`（**2h 41m 31s**） | `skipped`（命中缓存） | 首次完整分层缓存成功运行；未有同配方第二次全热跑 |
| Run `50095878194` | `research/ci-cache-61868` / `cancelled` | `16:04:05Z` → `17:10:31Z`（1h 06m 26s） | — | 被取消（仅部分运行，不可作为冷跑基准） |
| Run `50095351424` | `research/ci-cache-61868` / `failure` | `16:00:03Z` → `16:02:47Z` | — | source pin 截断失败（后由 `1b53d39` 修复） |
| Run `50093337948` | `research/ci-cache-61868` / `failure` | `15:49:50Z` → `15:54:52Z` | — | 初始分层缓存配置失败 |

### 量化结论与边界
- 目前仅有 **1 次完整成功的分层缓存运行**（Run `50112036229`，2h 41m 31s，且小源码缓存命中）。
- **尚缺同配方冷跑与二次全热跑的配对基准**，因此暂不编造加速比数字；待后续触发同配方 `research/ci-cache-61868` 冷/热双跑补齐精确百分比。
- **未实机验证**；ColorOS 17.0.2.300 开机上游仍未修复。
