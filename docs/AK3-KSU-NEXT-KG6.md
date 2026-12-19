# AK3 可选 Profile：`ksu-next-kg6`（KernelSU-Next dev kg6）

> **状态声明**：本 profile 仅提供与官方档（`official`，默认）并列的可选组装能力。**全部功能未实机验证**；`ColorOS 17.0.2.300` 开机问题上游仍未修复，禁止声称已修复或直接可刷机。

## 1. 来源与安全基线
- **组件来源**：`KernelSU-Next` dev artifact（`kg6`）。
- **vermagic 参考**：`6.18.65-4k-gc22205f6c5bc`（组装时须确保与目标 `Image` commit 匹配）。
- **闭源/dev 二进制不入库**：`kernelsu.ko`、`tools/ksud`、`susfs_guard` 均在组装时由外部传入，不在仓库中提交。
- **硬化基线保持**：`kCFI`、`SCS`、`HARDENED_USERCOPY` 均保持启用。

## 2. 并列可选设计与默认行为
| Profile | 默认 | 模板 | SUSFS autoload |
|---|---|---|---|
| `official` | 是 | `packaging/anykernel.sh.tmpl` | 不支持（传参即报错） |
| `ksu-next-kg6` | 否 | `packaging/anykernel-ksu-next-kg6.sh.tmpl` | 默认关闭，可选 `--susfs-autoload` |

## 3. 哈希钉版与 SUSFS Autoload 用法
默认清单：`packaging/profiles/ksu-next-kg6.json`（仓库内 `sha256` 占位为 `null`，避免伪造或固化未核验哈希）。

启用 `--strict` 时，`kernelsu.ko` 与 `tools/ksud` **必须**提供 64 位 SHA-256 钉版（通过 CLI 参数或 `--pin-manifest`），缺失或不匹配即失败退出；若同时传入 `--susfs-guard`，也会校验其 SHA-256。

```sh
python3 tools/ak3_assembly.py \
  --root-profile ksu-next-kg6 \
  --image <Image> \
  --kernelsu-ko <kg6-kernelsu.ko> --kernelsu-ko-sha256 <sha256> \
  --ksud <ksud> --ksud-sha256 <sha256> \
  --susfs-autoload \
  --susfs-guard <susfs_guard> --susfs-guard-sha256 <sha256> \
  --avb-footer <ak3_avb_footer> \
  --libhmbirdm <libhmbirdm.so> \
  --tuner <k618_tuner> \
  --ak3 <AnyKernel3 checkout> \
  --kernel-string "<string>" \
  --output dist/AnyKernel3-ksu-next-kg6.zip \
  --strict
```

- `--susfs-autoload` 默认关闭（`SUSFS_AUTOLOAD=0`）；开启后（`SUSFS_AUTOLOAD=1`）会在 `anykernel.sh` 中写入 `/data/adb/post-fs-data.d/99-charon-susfs-guard.sh`，在 `post-fs-data` 阶段尝试通过 `ksud` 加载 `susfs_guard`。
- 组装报告 JSON 会显式输出 `root_profile`、`susfs_autoload`、`dev_artifact_unverified: true`、`component_sha256` 与 `pin_status`。
