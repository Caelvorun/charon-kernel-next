# Charon Next · OnePlus 13 · Linux 6.18

A port of Google's Android Common Kernel **6.18** to the **OnePlus 13** (Snapdragon 8 Elite, SM8750 / `sun`), with all of the phone's vendor drivers rebuilt for 6.18.

**Charon Next status:** independent clean candidate; **no real-device validation yet**. Upstream test-76 / test-93 reports ColorOS 16/17 testing; those upstream reports are **not** Charon Next device acceptance. Actual module-load errors and ACK SELinux policy capability are retained. See [build notes](docs/CHARON-NEXT.md), [AK3 install & rollback guide](docs/AK3-INSTALL-AND-ROLLBACK.md), and [session review & ledger](docs/SESSION-REVIEW-2026-12-19.md).

| | |
|:--|:--|
| **Device** | OnePlus 13 (SM8750 / `sun` / `PJZ110`) |
| **Upstream-reported ROMs (reference only)** | ColorOS 16.0.10 CN (stock `6.6.118-android15-8`) and ColorOS 17 — not yet Charon device-verified |
| **Kernel (`main` baseline)** | ACK `android17-6.18-lts` at 6.18.65 (upstream `palazik` `5a43872f`), built with LLVM 22 |
| **6.18.68 / test-93 branches** | `integration/ak3-61868-capability-gaps` (CI build `50102081287`) & `integration/upstream-test93` (`c9d486fe`, not yet merged to `main`) |
| **Root** | `main` baseline is clean (no built-in root); independent AK3 workflow packages optional KernelSU LKM separately (`init_boot_auto_patch=false`) |
| **Downloads** | [Upstream releases (reference only)](https://github.com/palazik/op13_kernel_6.18/releases) |

## Features

The following are upstream test-76 reports, not Charon Next acceptance results.

- **Display and touch** — the OnePlus 13's own display driver with OnePlus' display extension: brightness, AOD and full-screen AOD
- **GPU** — Adreno 830, the OnePlus 13's GPU configuration, with GPU frequency scaling (`msm-adreno-tz`); screenshots and screen effects work
- **Video** — hardware encoding and decoding: screen recording, camera recording, video playback, Dolby Vision
- **Camera** — photos, video, flashlight, face unlock
- **Connectivity** — Wi-Fi, mobile data, adb over USB
- **Fingerprint** — under-display fingerprint (FOD)
- **Scheduler** — Qualcomm's WALT scheduler and `walt` CPU governor, with OnePlus' scheduler modules (`sched_assist` and its group) and CPU close loop
- **GEAS** — OnePlus' frame-aware performance controller for games, with its DDR and LLCC voting in the SoC's `bwmon` and `memlat` and its tuning files in `/proc/sys/geas`
- **Memory** — OnePlus' hybridswap and zram tuning, and the UX memory pool (`uxmem_opt`) ColorOS 17 uses
- **Battery and heat** — the phone suspends normally; testers report good standby drain and no overheating
- **Root** — official KernelSU, as a module built for this kernel (`android17-6.18_kernelsu.ko` in each release); KernelSU modules work as on any GKI kernel

## Known issues

- Charon Next is not yet device-tested. Upstream test-76 reports no known bugs.

Each release's notes list what changed and anything known to be broken in that build.

## Installing

Download `boot-full-testNN.img` from [Releases](https://github.com/palazik/op13_kernel_6.18/releases), then:

```bash
adb reboot bootloader
fastboot boot boot-full-testNN.img
```

Using `fastboot boot` is recommended: it runs the kernel once from RAM, and your installed kernel is back after the next restart.

From test-75 on, `boot-full` fits the 96 MB `boot` partition, so it can also be flashed. Back up your stock `boot` first, try the image with `fastboot boot`, and flash only a build without the bring-up logger (test-76 on), which restarts normally:

```bash
fastboot flash boot boot-full-testNN.img
```

To go back, flash your stock `boot`.

### Root (KernelSU)

From test-77 on, the kernel has no root built in. Root comes from the official KernelSU, loaded as a module by a patched `init_boot`. Up to test-76, KernelSU ([BakaSU](https://github.com/Baka-SU/BakaSU)) is built into the kernel instead, with its own manager app. You set this up once per ROM version:

1. Install the KernelSU manager app from its [releases](https://github.com/tiann/KernelSU/releases).
2. Get your ROM's stock `init_boot.img`, either from your ROM's OTA package or with [`tools/remote_payload.py`](tools/remote_payload.py).
3. Download `android17-6.18_kernelsu.ko` from the same release as the kernel image.
4. In the manager: **Install** → **Select a file** → pick `init_boot.img`, then **Select LKM** → pick `android17-6.18_kernelsu.ko`. The patched image lands in `Download`.
5. Flash it: `fastboot flash init_boot kernelsu_patched_*.img`, then boot the 6.18 kernel as above.

Use the `.ko` from the same release as the kernel: it's built for that exact kernel. The patched `init_boot` also boots your stock 6.6 kernel normally, just without root, because KernelSU skips a module that doesn't load. To remove root, flash your stock `init_boot`.

## Reporting problems

Logs from the running phone, with root:

```bash
adb shell "su -c 'logcat -b all -d -v threadtime'" > logcat.txt
adb shell "su -c 'dmesg'" > dmesg.txt
```

If the phone hangs or never finishes booting, restart it with Power + Volume Up and boot your normal kernel, then save the 6.18 kernel's log if it survived the restart:

```bash
adb shell "su -c 'cat /sys/fs/pstore/console-ramoops*'" > log.txt
```

For boot problems the regular image can't log, the bring-up logger can be built in: run the workflow with `logger` checked (`gh workflow run build.yml -f logger=true`). It keeps the whole boot's log in RAM across a Power + Volume Up restart, dumps the stuck tasks if Android hasn't started after 60 seconds, and holds restarts and panics on the current screen so the log isn't lost. In that log, `op13:` lines show where the boot got stuck, and `k618_load:` lines show which driver was loading.

## How it works

Drivers built for a 6.6 kernel can't load on 6.18, so most of the work is rebuilding the phone's drivers (over 700 of them) for 6.18. Every build checks each driver's imports against the module that provides them.

1. **Kernel** — Google's ACK 6.18, with the hooks and 6.6 behaviour the vendor drivers rely on ([`tools/prep_common.sh`](tools/prep_common.sh)) and its configuration ([`tools/config_gki.sh`](tools/config_gki.sh)).
2. **SoC drivers** — clocks, pin control, interconnects, power, IOMMU, storage, USB, PCIe and more, from OnePlus' SM8850 (OnePlus 15) kernel tree, which also covers the SM8750. Adapted to 6.18 following the Xiaomi 13 Pro port ([`scripts/build_soc.sh`](scripts/build_soc.sh), [`configs/op13_overrides.bzl`](configs/op13_overrides.bzl)).
3. **Qualcomm techpacks** — display, GPU, DSPs, secure world and other multimedia drivers ([`scripts/build_tp.sh`](scripts/build_tp.sh), [`scripts/tp_op13_fix.py`](scripts/tp_op13_fix.py)).
4. **OnePlus drivers** — built from OnePlus' own build definitions: the OnePlus 13's sources first, the OnePlus 15's for anything that doesn't build from them, with the 6.18 API changes applied ([`scripts/build_vendor.sh`](scripts/build_vendor.sh), [`scripts/vendor_fix618.py`](scripts/vendor_fix618.py), [`scripts/oplus_fix.py`](scripts/oplus_fix.py)). The display driver is the OnePlus 13's own, with OnePlus' extension ([`scripts/build_display.sh`](scripts/build_display.sh)).
5. **Boot image** ([`scripts/build_bootimg.sh`](scripts/build_bootimg.sh)) — the drivers and their load lists are packed into the kernel as an extra initramfs, unpacked after the phone's own ramdisks. They replace the 6.6 drivers without changing `vendor_boot`, `init_boot` or `vendor_dlkm`, which is why a single `fastboot boot` can run the whole kernel. A small loader (`k618_load`) loads the second-stage drivers right after the first stage.

The phone's stock device tree (in `vendor_boot`) stays in use, so every driver has to match OnePlus' SM8750 device tree.

### Notable fixes

| Area | Problem on 6.18 | Fix |
|:--|:--|:--|
| Display | The DRM device wouldn't open: 6.12+ requires drivers to declare unsigned file offsets | Declared in the OnePlus 13 driver (test-66) |
| GPU | Through shmem, ColorOS' per-app memory limits refused large GPU buffers: black screenshots, Telegram and AOD artifacts | KGSL uses its own page pools, as the OnePlus 13 configures it (test-68) |
| Video | 6.18's videobuf2 refuses buffer queues without a lock, so every codec open failed and Android fell back to software codecs | The video driver's metadata queues get a lock (test-68) |
| Scheduler | OnePlus' scheduler modules didn't handle 6.18's delayed dequeue of sleeping tasks | Ported (test-64) |
| Memory | OnePlus' own zsmalloc copy predates the 6.17 rework | Hybridswap runs on the kernel's zsmalloc, loaded before the kernel's `zram` (test-67) |
| Memory (ColorOS 17) | OnePlus' UX memory pool (`uxmem_opt`) handed slab pages that still held a reference, and its allocation hook stopped UX threads' large allocations from falling back to vmalloc. GPU buffers failed in app render threads: graphics glitches, Vulkan errors, black screenshots | Pool pages handed out frozen; the hook leaves the allocation flags alone, as the OnePlus 15's version does (test-70) |
| Mobile data | 6.18.65 flushes the IOMMU's TLB only when an unmap reports its range; Qualcomm's SMMU driver never did, so stale translations stayed. The mobile-data ring was read through one, its channel failed to start and the kernel panicked 12 s into the boot | The SMMU driver reports each unmapped range, so every unmap is flushed again (test-75) |
| Boot image | `boot-full` was larger than the 96 MB `boot` partition: it ran with `fastboot boot` but couldn't be flashed | The driver layer is zstd-compressed (~84 MB), and GKI's own kernel command line is kept; from [JlANBA's fork](https://github.com/JlANBA/op13_kernel_6.18) (test-75) |
| GPU frequency | The SoC's own copies of the GPU governors registered `msm-adreno-tz` before the GPU driver, whose built-in one then failed: the GPU stayed at its boot frequency | The SoC's copies left out; the GPU driver's governor scales the GPU (test-71) |

## Building

Builds run in [GitHub Actions](https://github.com/palazik/op13_kernel_6.18/actions), started by hand (`gh workflow run build.yml --ref dev`); about 35 minutes with a warm cache. To build locally on an x86_64 or arm64 Linux host with LLVM 22:

```bash
bash scripts/fetch.sh         # all sources at pinned revisions
bash scripts/get_clang.sh     # optional on x86_64: Google's clang instead of the system's
bash scripts/build_gki.sh     # kernel
bash scripts/build_soc.sh     # SoC drivers
bash scripts/build_tp.sh      # Qualcomm techpacks
bash scripts/build_oplus.sh   # OnePlus boot drivers
bash scripts/build_extra.sh   # touch drivers
bash scripts/build_vendor.sh  # all other OnePlus drivers, and WALT
bash scripts/build_display.sh # the OnePlus 13's display driver
bash scripts/build_bootimg.sh # boot images
bash scripts/build_ksu_lkm.sh # the KernelSU module for this kernel
```

Each CI run produces three images in its artifacts. Only `boot-full` is released; the other two are for narrowing problems down:

| Image | Contents |
|:--|:--|
| `boot-full.img` | The full kernel with every driver |
| `boot.img` | The same, but drivers new to the port (audio, camera, Wi-Fi, charger and others) aren't loaded; stops at the boot animation |
| `diag-nolayer.img` | The bare kernel without the rebuilt drivers; reaches first-stage init, then restarts after about 15 seconds |

## Tools

- [`tools/heat.sh`](tools/heat.sh) — shows what keeps the phone busy or warm (CPU and GPU load, temperatures, wakeups); run it as root on the phone. Usage is in the script's header.
- [`tools/remote_payload.py`](tools/remote_payload.py) — extracts single partitions from an OTA zip over HTTP without downloading the whole package.

## Credits

- **[JiaqiLi404/android_kernel_618_for_sm8550](https://github.com/JiaqiLi404/android_kernel_618_for_sm8550)** — the Xiaomi 13 Pro (SM8550) 6.18 port this project is based on: its SoC adaptation, driver build approach, kernel changes and boot-image method.
- **[OnePlusOSS](https://github.com/OnePlusOSS)** — [android_kernel_oneplus_sm8850](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8850), [android_kernel_modules_and_devicetree_oneplus_sm8850](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8850) and [android_kernel_modules_and_devicetree_oneplus_sm8750](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750).
- **[LineageOS/android_kernel_oneplus_sm8650-modules](https://github.com/LineageOS/android_kernel_oneplus_sm8650-modules)** — OnePlus' display extension for the OnePlus 12, used as a reference for the brightness interface.
- **[tiann/KernelSU](https://github.com/tiann/KernelSU)** — KernelSU, built as a module for this kernel.
- **[Baka-SU/BakaSU](https://github.com/Baka-SU/BakaSU)** — the KernelSU built into the kernel up to test-76.
- **Qualcomm** — the SoC and techpack drivers.
- **Google** — [Android Common Kernel](https://android.googlesource.com/kernel/common), [clang](https://android.googlesource.com/platform/prebuilts/clang/host/linux-x86) and [mkbootimg](https://android.googlesource.com/platform/system/tools/mkbootimg).
- **[JlANBA/op13_kernel_6.18](https://github.com/JlANBA/op13_kernel_6.18)** — the fix that makes `boot-full.img` flashable (a zstd-compressed driver layer that fits the 96 MB boot partition, and GKI's own kernel command line kept), and the official KernelSU module build (`scripts/build_ksu_lkm.sh`).
- **[palazik/android_kernel_common_oneplus_sm8750](https://github.com/palazik/android_kernel_common_oneplus_sm8750)** — the OnePlus 13 6.6 kernel this port starts from.

## License

GPL-2.0, like the kernel sources it builds. See [LICENSE](LICENSE).
