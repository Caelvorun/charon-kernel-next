# HMBird II 上游引用迁入说明（Charon Next 6.18）

## 1. 来源与钉版
- **内核侧开源驱动与补丁**：`JlANBA/op13_hmbird_II_6.18`（提交 `32a0b0273db9384a32d97da8629c2b2e2e248566`），按 `palazik/op13_kernel_6.18` 先例经 `scripts/fetch.sh` 拉取至 `src/hmbird/`。
- **构建期确定性幂等接入**：沿用 PR #10 约定，以 `patches/hmbird-ii/0001..0005-*.patch` 形式暂存并在构建期幂等应用：
  - `0001-fetch-hmbird.patch`：钉版 `src/hmbird`
  - `0002-prep-common-hmbird.patch`：在 `tools/prep_common.sh` 应用 `src/hmbird/patches/hmbird-ii/*.patch`
  - `0003-walt-fix-scx-guards.patch`：在 `scripts/walt_fix.py` 补齐 `scx_enabled()` 守卫
  - `0004-build-walt-hmbird-mode.patch`：在 `scripts/build_walt.sh` 新增 `hmbird` 模式
  - `0005-build-vendor-hmbird-hook.patch`：在 `scripts/build_vendor.sh` second-chance 轮次后构建 `oplus_bsp_sched_ext.ko`
- **闭源边界**：`libhmbirdm.so` 为唯一闭源 ColorOS 用户态插件，**永不入库**，仅以哈希钉版方式在外部组装阶段引入。

## 2. 安全基线约束（与上游 `palazik perf/gki.conf` 的差异）
- 上游 `perf/gki.conf` 含有 `-d CFI` 及多项关闭硬化项。
- 本仓 `perf/gki.conf` **明确保持** `-e CFI`（kCFI）、`-e SHADOW_CALL_STACK`（SCS）、`-e HARDENED_USERCOPY` 开启，并开启 `SCHED_CLASS_EXT`、`DEBUG_INFO_BTF_MODULES`、`MODULE_ALLOW_BTF_MISMATCH`。

## 3. 验证边界
- **未实机验证**：HMBird II 调度器加载、`oplus_bsp_sched_ext.ko` 稳定性与 `libhmbirdm.so` 联动尚未在真机验收。
- **ColorOS 17.0.2.300 开机**：上游仍未修复，本文档及本次 PR 均不宣称修复。
