# Charon Next AK3 刷入与回退操作说明（实验态）

> **实验状态声明**：当前产物标记为 `experimental`，尚未完成真机全功能验收。刷入前必须具备已验证的外部恢复手段，并提前将原厂 `boot` 与 `init_boot` 备份导出到设备外部。

## 1. 刷入入口与环境前提

`Charon-Next-Clean.zip` 使用 `tools/charon_ak3_install.sh` 作为 `anykernel.sh`，直接校验并写入完整签名的 `boot-full.img`（不做设备端重打包，不触碰 `init_boot`、`vbmeta` 或 `vendor` 分区）。脚本在写入前会强制检查以下全部条件，任一项不满足都会立即中止且不修改分区：

1. **执行环境**：仅允许在已开机 Android 系统中通过 Root 权限的 Kernel Flasher 执行（`id -u = 0`、`sys.boot_completed = 1`），明确禁止在 Recovery 或 OTA `/postinstall/tmp` 环境下运行。
2. **设备与系统**：设备代号需匹配 OnePlus 13（`dodge` / `PJZ110` / `CPH2653` / `CPH2655` / `OP5D0DL1` / `sun`），Android 主版本为 `16` 或 `17`。
3. **解锁状态**：要求 `ro.boot.flash.locked = 0` 且 `ro.boot.verifiedbootstate = orange`（AVB 使用上游测试密钥签名，仅支持已解锁 Bootloader）。
4. **槽位与容量门禁**：
   - 仅写入当前激活槽位（`ro.boot.slot_suffix` 必须为 `_a` 或 `_b`）。
   - 目标 `boot<slot>` 块设备容量必须严格等于 **100,663,296 字节（96 MiB）**，且包内 `boot-full.img` 大小与 `boot.sha256` 校验完全一致。
   - 现有 6.18.68 候选内核 `original_bytes` 超过 64 MiB，仅适用于已确认的 96 MiB `boot` 分区。

## 2. 自动备份与写入流程

1. 脚本以 `umask 077` 在 `/data/adb/charon-backups/boot-<slot>-XXXXXXXX` 创建隔离备份目录（拒绝符号链接）。
2. 自动备份当前槽位的 `boot<slot>` 与 `init_boot<slot>`，并逐一校验备份大小与 SHA-256 一致性。
3. 再次核对槽位未变化后，将 `boot-full.img` 写入 `/dev/block/by-name/boot<slot>`，执行 `sync` 并回读整分区 SHA-256 验证。
4. 刷入完成后**不会自动重启**，便于用户在重启前把备份目录拉出到电脑。

## 3. Root（KernelSU LKM）边界

- 当前封包设置 `init_boot_auto_patch=false`，**不会**修改 `init_boot`，也不会自动获取 Root。
- 如需 KernelSU，请在重启前使用官方 KernelSU Manager，配合随包提供的同版本 `android17-6.18_kernelsu.ko`（`vermagic` 与当前 6.18.68 内核匹配）手动修补对应的原厂 `init_boot.img`；切勿沿用旧 6.6 内核的 LKM。

## 4. 错误处理与回退

- **写入或回读校验失败**：脚本会自动将本次备份的 `backup/boot.img` 写回原槽位并再次校验哈希；若自动恢复也失败，脚本会给出明确告警，此时**严禁重启**，应保持开机状态通过已验证方式重新写回原厂 `boot`。
- **首选安全试跑方式**：正式刷入前，建议优先在 Fastboot 中使用临时启动测试：
  ```bash
  fastboot boot boot.img
  ```
- **手动回退原厂内核**：
  ```bash
  fastboot flash boot_<slot> stock_boot.img
  fastboot flash init_boot_<slot> stock_init_boot.img
  ```
- **安全补丁级别（SPL）注意事项**：若候选 `boot-full.img` 携带的 AVB 安全补丁级别高于当前 ROM 原厂 `boot`，启动后 Keystore 可能升级 SPL，导致直接刷回旧版原厂 `boot` 时触发降级拦截。在刷入前可通过 `tools/charon_boot_gate.py --boot boot.img --stock-report report.json` 核对 `patch_level_relation`。
