# AK3 assembly (reference package dissection)

Reference standard: `AnyKernel3-OP13-6.18.68-r3-Personal-KSU-LKM`
(package sha256 `cb1f8c23…d44`, dissected 2026-12-19, static analysis
only — no bundled binary was executed). This is a blended package:
most components are open-source and directly referenceable upstream
(including the HMBird II kernel side, see mapping below); only the
ColorOS userspace plugin `libhmbirdm.so` (and two small custom tools)
are closed binaries. The package is reproduced by assembling
components, not by syncing one upstream. Per-file hashes: `packaging/reference/reference-manifest.json`.
**Not physically validated. Do not call any assembled zip flashable
until the checklist below passes on device.**

## Composition

| File | Size | Identity |
|---|---|---|
| `Image` | 71,264,768 | ARM64 4K kernel `6.18.68-android17-0-gc22205f6c5bc-ab20261209-4k`, clang 22.0.1, built 2026-12-19. IKCONFIG embedded: `NOMOUNT=y`, `TMPFS_XATTR=y`, `KPROBES=y`, `MODULE_SIG=y` (SHA256/RSA), `SCHED_CLASS_EXT=y`, `JOYSTICK_XPAD_FF=y`, `LTO_NONE=y`, `KASAN=y`; no `CONFIG_KSU`/`SUSFS`/`FAS` (root is LKM, scheduling plugin is userspace/HAL side) |
| `kernelsu.ko` | 355,432 | KernelSU LKM, vermagic exactly matching Image release, author weishu, not stripped |
| `tools/ksud` | 5,375,536 | KernelSU daemon `3.3.1-78-gfa692d22 (uapi: 6)`; installer runs `ksud boot-patch --partition init_boot --kmi android17-6.18 --flash` |
| `tools/ak3_avb_footer` | 5,856 | Custom static tool: `extract`/`apply` preserving stock boot AVB2 os_version/security_patch/fingerprint (avbtool 1.3.0 lineage) |
| `k618_tuning.zip` | 1,239,577 | Add-on module v2.0 (`id=k618_kernel_tuning`, author Shaosu, credits palazik/walunt236/nakixii) |
| `anykernel.sh` | 3,574 | Customized: recovery flashing blocked (Kernel Flasher only), AVB footer preserve, init_boot auto-patch, add-on module auto-install, devices dodge/PJZ110/CPH2653/CPH2655/OP5D0DL1 |
| `tools/*` (8 files) + `LICENSE` + `META-INF/*` | — | Byte-identical to osm0sis/AnyKernel3 @ `41f04bdb` (verified by sha256) |

### Add-on module (`k618_tuning.zip`)

- `system/system_ext/lib64/libhmbirdm.so` (3,579,344): Oplus HMBird
  (hummingbird) AIDL service plugin (`IOplusHmbirdService`,
  `hmbird_plugin_main`) — the closed ColorOS userspace scheduling plugin (the only closed
  HMBird component; kernel side is open source, see mapping).
- `sys_hummingbird_scene_config.xml` (13,993, two copies): scene table
  (per-app CPU/HMBird policy, config version 20261029).
- `bin/k618_tuner` (5,424, static, stripped): tuning daemon started by
  `service.sh`; strings expose no readable sysfs paths (packed/opaque).
- `service.sh`: starts tuner, waits boot, checks
  `vendor.oplus.hardware.hummingbird.IOplusHmbirdService/default`,
  rewrites module.prop name/description by locale + live status.
- `customize.sh`: locale strings, warns when no KernelSU metamodule
  (meta-overlayfs/magic_mount) is active, sets perms/SELinux labels.
- `sepolicy.rule`: bpfloader / hal_gameopt / oplus_hmbird_proc allows.

## Component mapping

| Component | Source | Reproducibility |
|---|---|---|
| AK3 core tools, LICENSE, META-INF | osm0sis/AnyKernel3 @41f04bdb | Source checkout, byte-identical |
| `anykernel.sh` | This repo `packaging/anykernel.sh.tmpl` | In-repo template (`@KERNEL_STRING@`) |
| Add-on scripts/prop/sepolicy/scene XML | This repo `packaging/k618-tuning/` | In-repo text |
| `Image` | charon-kernel-next / kernel-build-sun build | Source-buildable; reference binary itself is a specific blended build (NoMount+tmpfs xattr+Gamepad FF), exact byte reproduction not expected |
| `kernelsu.ko` + `tools/ksud` | tiann/KernelSU official LKM (reference: 3.3.1-78; latest release v3.3.2 at dissection) | Official release / build; vermagic must match Image |
| `tools/ak3_avb_footer` | Unknown/custom (avbtool-derived) | Binary-only introduction, hash-pinned in manifest |
| HMBird II kernel side (`oplus_bsp_sched_ext` driver, GKI 6.18 patches, WALT/oplus fixes, config fragment) | JlANBA/op13_hmbird_II_6.18 (open source, Shaosu port); precedent: palazik/op13_kernel_6.18 `scripts/fetch.sh` references it as `src/hmbird` branch:main, built via `scripts/build_walt.sh` hmbird mode | Direct upstream reference, source-buildable |
| `libhmbirdm.so` | ColorOS userspace HMBird plugin — the only closed HMBird component, not distributed with the kernel | Binary-only introduction, hash-pinned |
| `bin/k618_tuner` | Unknown/custom | Binary-only introduction, hash-pinned |

Closed binaries are **never committed** to this public repo; assembly
takes them as external inputs. `--strict` fails unless every file
matches the reference manifest hash.

## Build

```sh
python3 tools/ak3_assembly.py \
  --image <Image> --kernelsu-ko <kernelsu.ko> --ksud <ksud> \
  --avb-footer <ak3_avb_footer> --libhmbirdm <libhmbirdm.so> \
  --tuner <k618_tuner> --ak3 <AnyKernel3 checkout @41f04bdb> \
  --kernel-string "<string>" --output dist/AnyKernel3.zip [--strict]
```

CI (`.github/workflows/charon-ak3-assembly.yml`) runs the unit test and
an offline assembly with placeholder components, asserting the zip file
list equals the reference manifest. Placeholder output is **not
flashable**.

## Differences vs reference

- Zip entry timestamps normalized (2026-01-01); entry order sorted.
- Add-on `META-INF` update-binary is a placeholder stub (reference
  100-byte stub not reproduced byte-for-byte); module install path via
  `ksud module install` does not use it.
- Any component supplied from a newer source (e.g. KernelSU v3.3.2,
  rebuilt Image) differs by hash; the assembly report lists every
  differing file. `--strict` turns that into a hard failure.

## Physical-device validation checklist (all unchecked)

- [ ] Exact PJZ110 ROM confirmed; stock boot + init_boot backed up off-device
- [ ] Flash via Kernel Flasher on ColorOS 17.0.2.300 and older; boots
- [ ] AVB footer preserved (os_version/patch/fingerprint unchanged)
- [ ] init_boot auto-patch succeeds; KernelSU manager recognizes LKM
- [ ] Add-on module installs, metamodule present, HMBird service found,
      module.prop shows Running status
- [ ] AOD/display, third-party-cable 100W charging, Wi-Fi/memory stability
- [ ] Rollback to stock boot/init_boot verified

## HMBird notes

- shadow3aaa/fas-rs is an independent open-source frame-aware
  scheduler; it is unrelated to HMBird and not part of this package.
- walunt236/oppo_oplus_realme_sm8750 `scripts/features/hmbird.sh`
  covers HMBIRD memory/IO patches for the 6.6 tree (wild_patches
  origin); reference only for this 6.18 assembly.
