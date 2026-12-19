# 上游 `palazik/op13_kernel_6.18` (`test-95`) 同步核对与差异记录

日期：2026-12-19（UTC+8）
上游对比范围：`5a43872f`（6.18.65 基线） → `ddd6fdf7`（`test-95`，共 65 个提交）
本项目基线：`Caelvorun/charon-kernel-next` `main` @ `8aeaa86f`（与上游无共同 Git 祖先，采用按提交/补丁选择性回迁，完整保留本地 OTA/bootchain 门禁与无内置 root 策略）。

## 事实核对：需求描述 vs 上游 `test-95` 实际内容

| 序号 | 需求中提到的更新日志项 | 上游 `palazik/op13_kernel_6.18` `ddd6fdf7` (`test-95`) 实际情况 | 处置状态 |
|---|---|---|---|
| 1 | 适配 ColorOS 17.0.2.300、修复升级 300 无法开机；原生显示特性回归、AOD 闪烁/偏色修复 | **事实不符**：上游 `test-95` Release Known Issues 明确写着 **`ColorOS 17.0.2.300 stops at the OnePlus logo. Being worked on. Stay on 17.0.1 or older for now.`**；且 `5a43872f...ddd6fdf7` 中无 AOD 闪烁/偏色/刷新率/调光/屏下指纹修复提交 | 未合并（上游尚未解决） |
| 2 | 修复第三方线材 100W 超级闪充 | **已在上游确认**：提交 `a8859c89`（`fix(charger): read the ADSP's charger type in 6.6's numbering`），将 6.6 的 `APPLE_BRICK_ID`（9）映射为 6.18 的 `POWER_SUPPLY_USB_TYPE_APPLE_BRICK_ID`（11） | **已提取补丁并离线验证**（`patches/upstream-test95/a8859c89-charger-adsp-usb-type.patch` + `tools/test_oplus_fix_upstream.py`） |
| 3 | 修复 Wi-Fi 与内存导致的偶发重启 | 上游在 `test-88`/`test-92` 中包含 OnePlus 13 原生 `qcacld` 修复（`16c76fe6`）、`cnss2` kCFI 重启 panic 修复（`5e1149b8`/`796dde6d`）、`mm_osvelte` Rust ashmem 结构体修复（`f9c627e2`） | 已在 `integration/upstream-test93` 分支中，后续 PR #6 已自 `walunt236` 同步 `209073ea` 与 `3d621493` 至 `main` |
| 4 | 提升流畅度与内存效率 | 上游 `test-92`/`test-95`（`6213c9d1`、`857e0a26`、`5a1c40be`）引入 `walunt236` 调优、backports 0001–0019、memcomp 0001–0019，但同时**关闭了 `kCFI`、`SHADOW_CALL_STACK`、`HARDENED_USERCOPY`** | **暂缓/排除**：与 `main` 安全硬化基线冲突，需独立性能/安全评审 |
| 5 | 刷机包内置 6.18 内核附加模块 v2.0（自动配置、中英文切换、元模块检测、运行状态简介） | **未在 `palazik/op13_kernel_6.18` 中找到**：上游 `test-95` 仅包含 AnyKernel3 刷机包与 `scripts/stock_boot.sh`，未见该附加模块 | 未合并（非该上游仓库内容） |
| 6 | KernelSU LKM 同步最新官方版本 | **方向相反**：上游自 `test-92`（`adadb376`）起已将 KernelSU **内置进内核**并**删除了 `scripts/build_ksu_lkm.sh`** | **保留本地策略**：`main` 维持无内置 root，继续保留 `scripts/build_ksu_lkm.sh` |

## 本 PR 实际改动

- `patches/upstream-test95/a8859c89-charger-adsp-usb-type.patch`：无冲突提取上游 `a8859c89` 针对 `scripts/oplus_fix.py` 和 `scripts/build_vendor.sh` 的补丁（可直接 `git apply`）。
- `tools/test_oplus_fix_upstream.py`：新增离线单测，校验 `git apply --check`、Python/Bash 语法、mock `oplus_hal_adsp.c` 补丁注入与幂等性。
- `docs/UPSTREAM-SYNC-TEST95-2026-12-19.md`：本同步核对与差异记录。

## 保留的本地独有改动（未被冲突覆盖）

- `tools/charon_boot_gate.py`、`tools/charon_ak3_package.py`、`tools/charon_ak3_install.sh`、`tools/charon_ota.py`、`tools/charon_ota_audit.py` 及全部 15 项离线单测。
- `preflight/*` 及 14 项离线单测。
- `.github/workflows/charon-ak3.yml`、`charon-ota-analysis.yml`、`charon-ota-audit.yml`。
- `scripts/build_ksu_lkm.sh`（无内置 root 策略）。
- `integration/upstream-test93` 分支保留不动，供后续审查 6.18.68 / `qcacld` / `mm_osvelte` / `cnss2` 等独立迁移。

## 待实机验证清单（严禁视为已验证）

- [ ] ColorOS 17.0.2.300 开机启动（上游 `test-95` 本身仍标注卡一加 Logo，未修复）
- [ ] 第三方线材 100W SuperVOOC 超级闪充（需在应用 `patches/upstream-test95/a8859c89-charger-adsp-usb-type.patch` 并重新构建 6.18 内核后实机测试）
- [ ] 原生显示特性、AOD 闪烁/偏色、自适应刷新率、调光、屏下指纹、亮度恢复
- [ ] Wi-Fi / 内存长期稳定性与偶发重启观察
- [ ] 离线构建后的 AK3 重打包与 `PJZ110` 实机刷入/回退验证
