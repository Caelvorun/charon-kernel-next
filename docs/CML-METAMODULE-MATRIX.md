# Charon 6.18 元模块（CML）完整支持矩阵

状态：2026-12-31 审计结论（`#260` / `#265`）；基于 `exp/op13-61868-native-susfs@56b25cb0c8` 与 `exp/op13-61868-sukisu-nova@4d5919fa9b` 源码与上游实查。**实机验证全部未做**，实机刷验待用户确认 ROM 与回退方案。

## 兼容矩阵（7 家目标 + MountSerial 核查）

| 元模块 | 核实版本 / 上游 | 挂载引擎 | 与内置 `CONFIG_NOMOUNT=y` 关系 | 所需内核选项 / LKM | 单活动元模块 / 生命周期 / 回退 |
|---|---|---|---|---|---|
| **NoMount** | `v2.4.1` (`maxsteeel/nomount`) | VFS 注入（wire protocol v24） | **原生匹配**（基线 `CONFIG_NOMOUNT=y` 来源） | `CONFIG_NOMOUNT=y`（默认）或同 KMI LKM | 单活动元模块；无挂载表残留；卸载/禁用模块即回退 |
| **NoMount Suite** | `v1.4.3` (`Bouteillepleine/NoMount-Suite`，engine v36) | VFS 注入（内置优先，缺失时回落 GKI 5.10–6.18 LKM） | **原生匹配**（优先直接复用内置 `CONFIG_NOMOUNT=y`） | `CONFIG_NOMOUNT=y` 或 `android17-6.18` LKM | 单活动元模块；自带 bootloop guard 与状态诊断 |
| **Hybrid Mount** | `v6.3.0` (`Hybrid-Mount/meta-hybrid_mount`) | 三引擎：OverlayFS + Magic Mount + VFS（NoMount fork，含 Android 17 LKM） | **VFS 引擎互斥**：内置 `CONFIG_NOMOUNT=y` 与 Hybrid VFS 均劫持 inode operations，`hybrid_mount` 拒绝在已内置 NoMount 的内核加载 VFS LKM；仅用 OverlayFS/Magic Mount 模式可共存 | OverlayFS/Magic：`OVERLAY_FS=y`、`TMPFS_XATTR=y`、`TMPFS_POSIX_ACL=y`、`EXT4_FS=y`；VFS LKM 需 **`nomount_mode=off`**（`CONFIG_NOMOUNT=n`） | 单活动元模块；按模块/路径路由引擎 + 自动回落；boot ledger 事务追踪 |
| **Kagami Mount Lab** | `v0.2.0` (`tr1ckyv2/Kagami-mount-lab`) | Kasumi VFS + OverlayFS + Magic Mount | **Kasumi VFS 互斥**：Kasumi VFS LKM 不应与内置 `CONFIG_NOMOUNT=y` 同内核并存；OverlayFS/Magic Mount 回落模式可共存 | OverlayFS/Magic 同上；Kasumi VFS 需 **`nomount_mode=off`** + 匹配 KMI LKM | 单活动元模块；内置配置 checkpoint 与回滚 |
| **meta-magic_mount-rs** | `v4.3.1` (`Tools-cx-app/meta-magic_mount-rs`) | 纯用户态 Magic Mount（tmpfs + bind mount） | **完全兼容**（无内核 VFS hook） | `TMPFS_XATTR=y`、`TMPFS_POSIX_ACL=y`（基线已开） | 单活动元模块；支持 Lua API 1/2 挂载钩子；禁用即回退 |
| **meta-overlayfs** | `v1.3.1` (`KernelSU-Modules-Repo/meta-overlayfs`，2026-10-21 归档；社区续作 `RipperHybrid/Meta-Overlayfsx`) | 纯用户态 OverlayFS + ext4 staging 镜像 | **完全兼容**（无内核 VFS hook） | `OVERLAY_FS=y`、`EXT4_FS=y`、`BLK_DEV_LOOP=y`（基线已开） | 单活动元模块（`/data/adb/metamodule` 软链）；双目录元数据/镜像分离，停用即回退 |
| **Mountify** | 开源版止于 2025-02（原仓删除），**闭源分发件继续维护**；ext4 LKM 由 Hybrid Mount 同步维护 | 用户态 OverlayFS / tmpfs / ext4 loop | **按闭源分发件兼容处理**（不触碰内置 NoMount inode hook） | `OVERLAY_FS=y`、`TMPFS_XATTR=y`、`TMPFS_POSIX_ACL=y`、`EXT4_FS=y` | 单活动元模块；按闭源包发布规范部署与卸载回退 |
| **MountSerial** | 上游未核实（GitHub 与公开检索均无对应仓库） | — | — | 待用户提供上游仓库或确认名称 | 暂不纳入自动构建 |

## 内核侧配合改动清单

1. **显式门禁保护公共用户态元模块依赖**：在统一编译工作流 `.github/workflows/op13-61868-manager-matrix.yml` 中显式校验 `CONFIG_OVERLAY_FS=y`、`CONFIG_TMPFS_XATTR=y`、`CONFIG_TMPFS_POSIX_ACL=y`、`CONFIG_EXT4_FS=y`，防止后续 `gki.conf` 变更导致回退。
2. **新增构建开关 `nomount_mode`（`builtin` / `off`）**：
   - `builtin`（默认）：保留 `CONFIG_NOMOUNT=y`，直接服务 NoMount / NoMount Suite 与纯用户态元模块（`meta-magic_mount-rs` / `meta-overlayfs` / `Mountify` / Hybrid Mount OverlayFS-Magic 模式）。
   - `off`：关闭 `CONFIG_NOMOUNT`（`# CONFIG_NOMOUNT is not set`），消除与 Hybrid Mount VFS LKM / Kagami Mount Lab Kasumi VFS LKM 的 inode-op 劫持冲突，实现 7 家元模块无互斥死角的完整支持。
3. **单活动元模块约束**：Android 运行时仅允许 `/data/adb/metamodule` 指向单个活跃元模块；切换元模块前需先卸载旧元模块并重启，避免残留挂载规则。
