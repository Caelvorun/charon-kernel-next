# memcomp Live Hooks 迁入与逐项开关说明

## 1. 来源与已验证 Guest KUnit 证据
从已通过 ARM64 QEMU guest 验证的分支选择性迁入核心适配接口与 KUnit 测试框架（**严禁整分支合并**）：
- **LZ4KD**（`research/memcomp-lz4kd-guest-61868` `5b4e3a8`，Run `49853586355` 绿）：`tools/charon_lz4kd.c`、`tools/charon_lz4kd_test.c`（`charon-lz4kd-acomp` KUnit 套件）。
- **SDDC**（`research/memcomp-sddc-zs-61868` `9567b32`，Run `50111937737` 绿）：`tools/charon_mc_sddc.h`（独立工作区契约）。
- **ZMS**（`research/memcomp-zms-policy-61868` `c44b4d0` Run `50089154775` 绿、`research/memcomp-zms-transaction-61868` `58c9a95` Run `50091131522` 绿）。

## 2. 默认行为与独立开关
经 `tools/charon_memcomp_config.sh` 统一控制，**默认压缩后端保持 `lz4` 不变**，三项实验性能力默认关闭且互不耦合：
- `CHARON_MEMCOMP_DEFAULT=lz4`（硬约束：拒绝改离 `lz4`）
- `CHARON_MEMCOMP_LZ4KD=0|1`（`CONFIG_CHARON_MEMCOMP_LZ4KD=m`）
- `CHARON_MEMCOMP_SDDC=0|1`（`CONFIG_CHARON_MEMCOMP_SDDC=y`）
- `CHARON_MEMCOMP_ZMS=0|1`（`CONFIG_CHARON_MEMCOMP_ZMS=y`）

安全基线硬约束：脚本会拒绝任何关闭 `CFI`（kCFI）、`SHADOW_CALL_STACK`（SCS）或 `HARDENED_USERCOPY` 的配置输入。

## 3. 验证边界与阻塞项
- **离线验证**：`tools/test_memcomp_toggles.py` 覆盖语法、默认 `lz4`、三项独立开关、拒绝改默认后端、拒绝关闭硬化基线。
- **KUnit 真跑边界**：雨云 VPS 仅 2 vCPU / 3.8GB RAM，无法本地编译 6.18 GKI 内核运行完整 KUnit；完整 KUnit 复跑仍需在 GitHub Actions（沿用 `charon-lz4kd-guest.yml` / `charon-sddc-zs.yml` / `charon-zms-transaction.yml`）触发。
- **未实机验证**：接 live runtime memcomp 路径后仍需真机内存压力与稳定性验收；**ColorOS 17.0.2.300 开机**上游仍未修复。
