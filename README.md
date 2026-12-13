# OnePlus 13 · Linux 6.18 (Flashable + Official KernelSU LKM Fork)

A customized fork of [palazik/op13_kernel_6.18](https://github.com/palazik/op13_kernel_6.18) porting Google's Android Common Kernel **6.18.67 LTS** to the **OnePlus 13** (Snapdragon 8 Elite, SM8750 / `sun`), configured for **direct `fastboot flash boot`**, **official KernelSU LKM**, **standard GKI naming**, **cellular `rmnet_shs` QMI leak fix**, **full OnePlus proprietary tuning**, and **gamepad force-feedback / vibration redirection**.

**Status:** based on upstream **test-86** (`android17-6.18-lts` 6.18.67 with Oryon AutoFDO, `-O3`, ADIOS, BBRv3, kCFI reboot fix, and flashable AVB footer + built-in `CONFIG_CMDLINE`), enhanced with **open-source HMBird II (`sched_ext`) kernel driver**, **`memcomp` in-memory compressed backend (direct LZ4 fast path)**, **Oryon BBML2 linear mapping**, **SLUB sheaves**, **Linux 7.0 `folio_zero_user`**, and **`vmalloc/vmap` CONT_PTE**. Tested on **ColorOS 17 (`PJZ110_17.0.2.301`)** with Kernel Flasher AK3 + direct `fastboot flash boot_a`, normal reboots, gaming stability, and official KernelSU LKM (`32771`) root.

| | |
|:--|:--|
| **Device** | OnePlus 13 (SM8750 / `PJZ110`) |
| **Tested ROMs** | ColorOS 16.0.10 CN and ColorOS 17 (`PJZ110_17.0.2.301`) |
| **Kernel** | ACK `android17-6.18-lts` (`6.18.67-android17-0-gc22205f6c5bc-ab20261209-4k`), built with LLVM 22 (`OP13_PERF=1`) |
| **Root** | Clean kernel (BakaSU removed) + matched official [KernelSU](https://github.com/tiann/KernelSU) (`0bd0e288` / `32771`) out-of-tree LKM (`android17-6.18_kernelsu.ko`) |
| **Memory** | `memcomp` (`CONFIG_MEMCOMP=y`, `ZRAM=n`, `ZSWAP=n`) with direct LZ4 fast path & `-O3` |
| **Scheduler** | Qualcomm WALT + open-source HMBird II (`sched_ext`) kernel driver (`oplus_bsp_sched_ext.ko`) & `hmbird` cpufreq governor |
| **Boot Image** | Directly flashable `boot-full.img` (with stock AVB properties) & dual AnyKernel3 zips (`scripts/build_ak3.sh`, Android Kernel Flasher only) |
| **Upstream & Credits** | [palazik/op13_kernel_6.18](https://github.com/palazik/op13_kernel_6.18) (`test-86`), [walunt236/op13_kernel_6.18](https://github.com/walunt236/op13_kernel_6.18) (6.18 `memcomp` & MM optimizations), [nakixii/memcomp](https://github.com/nakixii/memcomp) |

## What this fork changes over upstream

- **Open-source HMBird II (`sched_ext`) kernel support** — enables `CONFIG_SCHED_CLASS_EXT=y`, adds the GPLv2 `oplus_bsp_sched_ext.ko` driver (`vendor_ext/oplus_bsp_sched_ext/`) with 6.18 BTF kfuncs, `hmbird` cpufreq governor (`SCHED_CPUFREQ_IOWAIT` flag isolation), and `fair.c` / WALT / `sched_assist` / `locking_strategy` SCX transition guards. *(Proprietary userspace plugins such as `libhmbirdm.so` and scene XMLs are NOT included in this repository or releases.)*
- **`memcomp` compressed memory backend (direct LZ4)** — integrates the 15-patch 6.18 `memcomp` series from `walunt236/op13_kernel_6.18` (`CONFIG_MEMCOMP=y`, `ZRAM=n`, `ZSWAP=n`) with direct `LZ4_compress_default` / `LZ4_decompress_safe` fast path and `-O3` on `memcomp.o` / `zsmalloc.o`.
- **Additional 6.18 MM & ARM64 performance optimizations** — imports Oryon BBML2 no-abort linear block mapping, SLUB per-CPU sheaves (capacity 32) for `dentry`, `filp`, and `skbuff_head_cache`, hot-path `-O3` (`vma`, `mmap`, `huge_memory`, `madvise`, `contpte`), Linux 7.0 `folio_zero_user` contiguous zeroing (`clear_pages()`), and `vmalloc/vmap` v12 arm64 `CONT_PTE` block mapping.
- **Performance tuning & upstream `test-86` features** — includes `OP13_PERF=1` (Oryon AutoFDO, `-O3`, ADIOS I/O scheduler, BBRv3 + `fq`, Lazy Preemption, NEON LZ4, per-VMA lock page fault retry), `cnss2` kCFI reboot panic fix, flashable AVB footer (`device/op13/stock/avb-boot.txt`) + built-in `CONFIG_CMDLINE`, Wi-Fi MAC / `Android/data` privacy fixes, and extra Netfilter modules (`TTL`/`HL`, `addrtype`, IPv6 NAT/MASQUERADE, `ipset`).
- **Native OP13 `rmnet_shs` / `rmnet_perf` + 32 IPA mux channels** — fixes the ~24h mobile network drop (`shsusrd` QMI WDS client ID exhaustion / `SETUP_DATA_CALL 0xffff`) and raises `rmnet_ipa.c` `MAX_NUM_OF_MUX_CHANNEL` from `15` to `32` for ColorOS 17's 21 `rmnet` interfaces.
- **Standard GKI kernel name & real build date** — uses official GKI long format (`6.18.67-android17-0-gc22205f6c5bc-ab20261209-4k`) and sets `KBUILD_BUILD_TIMESTAMP` to the real English UTC build time instead of a hardcoded date.
- **Official KernelSU LKM (`32771` / `0bd0e288`)** — builds matched official `android17-6.18_kernelsu.ko` (0-byte `__versions`, verified with KernelSU's `check_symbol` against the built `vmlinux`) via [`scripts/build_ksu_lkm.sh`](scripts/build_ksu_lkm.sh).
- **Full gamepad force-feedback (vibration)** — enables `CONFIG_JOYSTICK_XPAD_FF`, `CONFIG_JOYSTICK_XPAD_LEDS`, `CONFIG_HID_PID`, `CONFIG_LOGITECH_FF`, `CONFIG_LOGIRUMBLEPAD2_FF`, `CONFIG_HID_BETOP_FF`, `CONFIG_STEAM_FF`, and `CONFIG_HID_GOOGLE_STADIA_FF` alongside `INPUT_FF_MEMLESS`, `PLAYSTATION_FF`, `SONY_FF`, and `NINTENDO_FF`.
- **Built-in NoMount VFS + `tmpfs` xattr/ACL (`CONFIG_NOMOUNT=y`, `CONFIG_TMPFS_XATTR=y`, `CONFIG_TMPFS_POSIX_ACL=y`)** — integrates [maxsteeel/nomount](https://github.com/maxsteeel/nomount) and full `tmpfs` SELinux xattr/ACL support directly into the kernel so NoMount and overlayfs/tmpfs KernelSU metamodules work natively on 6.18.
- **AnyKernel3 packaging** — [`scripts/build_ak3.sh`](scripts/build_ak3.sh) builds Clean and KSU-LKM AnyKernel3 zips (Recovery flashing is intentionally blocked; flash inside Android via Kernel Flasher).

## Features

Everything below is supported on ColorOS 16 and 17:

- **Display and touch** — the OnePlus 13's own display driver with OnePlus' display extension: brightness, AOD and full-screen AOD
- **GPU** — Adreno 830, the OnePlus 13's GPU configuration, with GPU frequency scaling (`msm-adreno-tz`); screenshots and screen effects work
- **Video** — hardware encoding and decoding: screen recording, camera recording, video playback, Dolby Vision
- **Camera** — photos, video, flashlight, face unlock
- **Connectivity** — Cellular/5G SIM, mobile data, Wi-Fi, adb over USB
- **Fingerprint** — under-display fingerprint (FOD)
- **Scheduler** — Qualcomm's WALT scheduler (`sched_auto_penalty` working) and `walt` CPU governor, with OnePlus' scheduler modules (`sched_assist`, `frame_boost` `/proc/sys/fbg`, `oplus_network_game_first`) and CPU close loop
- **GEAS** — OnePlus' frame-aware performance controller for games, with its DDR and LLCC voting in the SoC's `bwmon` and `memlat` and its tuning files in `/proc/sys/geas`
- **Memory** — OnePlus' hybridswap and zram tuning, and the UX memory pool (`uxmem_opt`) ColorOS 17 uses
- **Battery and charging** — normal `oplus_chg_v2` gauge/charging and standby drain
- **Gamepad vibration** — full USB/Bluetooth HID & XPad force-feedback drivers built in
- **Root** — matched official KernelSU LKM (`android17-6.18_kernelsu.ko`)

## Notes & compatibility

- **KernelSU metamodule**: [NoMount](https://github.com/maxsteeel/nomount) is built directly into the kernel (`CONFIG_NOMOUNT=y`), so both **NoMount** (zero-mount VFS redirection) and userspace metamodules like **`meta-overlayfs`** work natively on 6.18.67 LTS.
- **Gamepad vibration redirection**: to route Android system/game vibration to connected gamepads, enable Android's built-in setting:
  ```bash
  adb shell settings put system vibrate_input_devices 1
  ```

## Installing

> **⚠️ IMPORTANT — AVB / `vbmeta` note**
>
> `boot-full.img` now carries a universal AVB footer (no ROM properties), so direct `fastboot flash boot boot-full.img` works out of the box. If you flash via AnyKernel3 or encounter a fastboot bootloop on your ROM, disable AVB (`vbmeta` verification):
> ```bash
> fastboot --disable-verity --disable-verification flash vbmeta vbmeta.img
> ```

Always back up your stock `boot` and `init_boot` partitions first.

1. **Test first (lossless, from RAM):**
   ```bash
   adb reboot bootloader
   fastboot boot boot-full.img
   ```
2. **Flash via AnyKernel3 (Kernel Flasher / Horizon Kernel Flasher):**
   - `AnyKernel3-OP13-*-KSU-LKM.zip` — flashes `Image` to `boot` **and** automatically patches & flashes your active `init_boot` with the matched official KernelSU LKM (`android17-6.18_kernelsu.ko`).
   - `AnyKernel3-OP13-*-Clean.zip` — flashes the clean `Image` to `boot` only (leaves `init_boot` untouched).
3. **Or flash manually via `fastboot`:**
   ```bash
   fastboot flash boot boot-full.img
   ```
   For official KernelSU LKM root, patch your stock `init_boot.img` with the matched `android17-6.18_kernelsu.ko` using the official KernelSU Manager (or `ksud boot-patch -b init_boot.img -m android17-6.18_kernelsu.ko`) and flash `init_boot`.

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
| Cellular drop (~24h) | OnePlus 13's obfuscated `rmnet_shs` failed to build on 6.18 (`softnet_data->dropped` removed), falling back to OnePlus 15's `rmnet_shs.ko`. The netlink ABI mismatch made `shsusrd` leak QMI WDS clients until the modem returned `QMI_ERR_CLIENT_IDS_EXHAUSTED_V01` (`SETUP_DATA_CALL 0xffff`) | Patched OP13's `rmnet_shs_main.c` (`numa_drop_add`) and `rmnet_perf_tcp.c` in `scripts/oplus_fix.py` so both build natively from `op13` |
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
bash scripts/build_bootimg.sh # boot images (ZSTD initramfs, < 96 MB)
bash scripts/build_ksu_lkm.sh # matched official KernelSU LKM (android17-6.18_kernelsu.ko)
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
- **[Baka-SU/BakaSU](https://github.com/Baka-SU/BakaSU)** — the KernelSU built into the kernel.
- **Qualcomm** — the SoC and techpack drivers.
- **Google** — [Android Common Kernel](https://android.googlesource.com/kernel/common), [clang](https://android.googlesource.com/platform/prebuilts/clang/host/linux-x86) and [mkbootimg](https://android.googlesource.com/platform/system/tools/mkbootimg).
- **[JlANBA/op13_kernel_6.18](https://github.com/JlANBA/op13_kernel_6.18)** — the fix that makes `boot-full.img` flashable: a zstd-compressed driver layer that fits the 96 MB boot partition, and GKI's own kernel command line kept.
- **[palazik/android_kernel_common_oneplus_sm8750](https://github.com/palazik/android_kernel_common_oneplus_sm8750)** — the OnePlus 13 6.6 kernel this port starts from.

## License

GPL-2.0, like the kernel sources it builds. See [LICENSE](LICENSE).
