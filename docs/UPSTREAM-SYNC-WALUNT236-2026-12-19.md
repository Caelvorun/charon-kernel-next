# 基线源头纠正与 `walunt236/op13_kernel_6.18` (`6485ec57`) 审计同步

日期：2026-12-19（UTC+8）
目标仓库：`Caelvorun/charon-kernel-next` `main`（同步前基线 `49eddbf1`，含 PR #4 / PR #5）
主参考源：`walunt236/op13_kernel_6.18` `main` @ `6485ec57`（2026-12-18）、`dev` @ `ce4522da`（2026-12-06）
交叉核查：`palazik/op13_kernel_6.18` (`ddd6fdf7`, test-95) 及全部近期活跃 fork（`hybacmb`、`tr1ckyv2`、`JlANBA`、`Sule8888`、`Ruobai-GIT`、`Goldzxcbug/pad2p_kernel_6.18`）。

## 源头定位结论

- **`walunt236/gki-kernel-build`**：GitHub 返回 404（不存在或非公开）。`walunt236` 公开仓库仅 4 个：`op13_kernel_6.18`、`AnyKernel3`、`android_kernel_common_oneplus_sm8750`、`oppo_oplus_realme_sm8750`。
- **`walunt236/op13_kernel_6.18`**：无 GitHub Releases；主力分支为 `main`（`6485ec57`，Run #116），`dev` 停留在 2026-12-06（`ce4522da`）。
- **“转发更新日志”的真实源头结论**：在 `walunt236/op13_kernel_6.18`、`palazik/op13_kernel_6.18` 以及全部公开活跃 fork 中，均**未找到**同时包含以下全部 6 项（尤其 `6.18 内核附加模块 v2.0`、`ColorOS 17.0.2.300 开机已修复`、`AOD 闪烁/偏色修复`）的 Release 或 commit 原文。该更新日志很可能来自私有/群内分发版本或第三方重打包发布者，而非 `walunt236/op13_kernel_6.18` 或 `palazik/op13_kernel_6.18` 公开提交。

## 逐项对照表

| 序号 | 更新日志项 | `walunt236/op13_kernel_6.18` (`6485ec57`) | 其他公开 fork / 上游证据 | 本仓库处置 |
|---|---|---|---|---|
| 1 | ColorOS 17.0.2.300 适配修复开机 | **不存在**（`HANDOFF.md` 未提及 17.0.2.300） | `palazik` test-95 Release 原文仍写：`ColorOS 17.0.2.300 stops at the OnePlus logo. Being worked on.` | **未合入**（待上游/实机定位） |
| 2 | 原生显示 / AOD 回归修复 | **不存在**（无 AOD/闪烁/偏色修复 commit） | `palazik` / `JlANBA` / `Sule8888` / `Ruobai-GIT` / `hybacmb` / `tr1ckyv2` 均无相关提交 | **未合入**（待实机） |
| 3 | 第三方线材 100W | **不存在**（`walunt236` `main` 未合入 `a8859c89`） | `palazik` test-95 `a8859c89` 确认存在 | **已在 PR #5 暂存补丁，PR #10 接入 `build.yml`** |
| 4 | Wi-Fi / 内存偶发重启 | **存在两项核心修复**：`209073ea`（`mm_osvelte` Rust ashmem 解引用 panic 修复，`lowmem-dbg.c` + `proc-memstat.c`）；`3d621493`（cherry-pick `16c76fe6`，OP13 原生 `qcacld` 6.18 修复） | `cnss2` kCFI `update_status`（`5e1149b8`/`796dde6d`）已在我们 `scripts/oplus_fix.py:922` | **PR #6 暂存，PR #10 接入 `build.yml`**（不重复 `cnss2`） |
| 5 | 流畅度 / 内存效率 | **存在，但伴随关闭安全硬化**：`63d87b8e`（关 `kCFI`）、`79a56bfb`（关 `SCS`/`HARDENED_USERCOPY`）、`2959916e`（memcomp 64B + binder_debug 短路）、`opt/patches/0001-0021` | `palazik` test-95 同源（`857e0a26`/`5a1c40be`） | **暂缓/排除关闭安全硬化的部分**，严格保留 `kCFI`/`SCS`/`HARDENED_USERCOPY` |
| 6 | 刷机包内置 6.18 内核附加模块 v2.0 | **不存在**（`walunt236` 仅含 `opt/io_prefetch`、`opt/scx_oryon`、`opt/device_check.sh`） | 全部公开 fork 及全网搜索均未命中 | **未合入** |
| 7 | KernelSU LKM 同步最新官方 | **方向相反**：`walunt236` `FORK.md` 明确内置官方 `tiann/KernelSU`（`opt/apply_inject.py`），非 LKM | `Ruobai-GIT` `d167c2ae`（LKM 32774）、`JlANBA` `3fe9816a`（32773）；`palazik` test-92+ 亦改为内置 | **保留本地 `scripts/build_ksu_lkm.sh`**（无内置 root 策略） |

## 本 PR 实际同步内容（零安全降级）

1. `scripts/oplus_fix.py`：合入 `walunt236` `209073ea`（`mm_osvelte/lowmem-dbg.c` `iter_ashmem()` 与 `mm_osvelte/proc-memstat.c` `match_file()` 6.18 Rust ashmem 短路保护，根治低内存 / `lmkd` 场景缺页 panic）。
2. `scripts/vendor_fix618.py`：合入 `walunt236` `3d621493` / `palazik` `16c76fe6`（`fix_qcacld()`：`qdf_nbuf_frag.c` `page_frag_cache_drain()`、`wlan_hdd_cfg80211.c` `set_monitor_channel` `net_device` 参数与 `get_tx_power` 去 `link_id`）。
3. `tools/test_walunt_wifi_osvelte.py`：新增离线单测，校验语法、mock 补丁注入与幂等性，以及 `tools/config_gki.sh` 未关闭 `kCFI`/`SCS`/`HARDENED_USERCOPY`。
4. 完整保留本地 OTA/bootchain 门禁（`tools/charon_*.py`、`preflight/*`、`.github/workflows/charon-*.yml`）与无内置 root 策略（`scripts/build_ksu_lkm.sh`）。

## 待实机验证清单（严禁冒充已验证）

- [ ] ColorOS 17.0.2.300 启动（公开源均未修复）
- [ ] 原生显示特性 / AOD 闪烁偏色 / 刷新率 / 调光 / 屏下指纹
- [ ] 第三方线材 100W 充电（PR #5 暂存、PR #10 已接入 `build.yml`，需重编内核后测）
- [ ] `mm_osvelte` 低内存与 `lowmem_dbg/dump` 稳定性（PR #6 暂存、PR #10 已接入 `build.yml`，需重编内核后实机验证）
- [ ] OP13 原生 `qcacld` Wi-Fi 与深度休眠/偶发重启稳定性（PR #6 暂存、PR #10 已接入 `build.yml`，需重编内核后实机验证）
- [ ] AK3 实机刷入与回退
