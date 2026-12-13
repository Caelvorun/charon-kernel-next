#!/bin/bash
# build_ak3.sh: package out/boot/boot-full.img's full Image (with zstd driver initramfs + built-in cmdline)
# into two AnyKernel3 zips:
#   1. AnyKernel3-OP13-<KVER>-Clean.zip   (boot Image only, untouched init_boot)
#   2. AnyKernel3-OP13-<KVER>-KSU-LKM.zip (boot Image + auto-patch init_boot with matched official KernelSU LKM)
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"

BOOT_FULL="$ROOT/out/boot/boot-full.img"
KSU_KO="$ROOT/out/ksu-lkm/android17-6.18_kernelsu.ko"
KSUD_BIN="$ROOT/tools/ksud-arm64"
[ -f "$BOOT_FULL" ] || { echo "build_ak3: missing $BOOT_FULL"; exit 1; }
[ -d "$ROOT/tools/AnyKernel3" ] || { echo "build_ak3: missing tools/AnyKernel3"; exit 1; }

KVER=$(cat "$ROOT/out/gki/include/config/kernel.release" 2>/dev/null || echo "6.18-op13")
STAGE="$ROOT/out/ak3-stage"
rm -rf "$STAGE"
mkdir -p "$STAGE/unpack"

# Extract the exact full Image from boot-full.img (includes zstd initramfs-full.cpio + built-in cmdline)
python3 "$ROOT/src/mkbootimg/unpack_bootimg.py" --boot_img "$BOOT_FULL" --out "$STAGE/unpack" > /dev/null
[ -f "$STAGE/unpack/kernel" ] || { echo "build_ak3: unpack_bootimg failed to produce kernel"; exit 1; }

build_zip() {
	local variant=$1 label=$2 out_zip=$3 extra_script=$4
	local dir="$STAGE/ak3-$variant"
	rm -rf "$dir" && mkdir -p "$dir"
	cp -a "$ROOT/tools/AnyKernel3/META-INF" "$dir/"
	cp -a "$ROOT/tools/AnyKernel3/tools" "$dir/"
	cp -a "$ROOT/tools/AnyKernel3/LICENSE" "$dir/"
	cp "$STAGE/unpack/kernel" "$dir/Image"

	if [ "$variant" = "ksu-lkm" ]; then
		cp "$KSUD_BIN" "$dir/tools/ksud"
		chmod 755 "$dir/tools/ksud"
		cp "$KSU_KO" "$dir/kernelsu.ko"
	fi

	cat > "$dir/anykernel.sh" <<EOF
### AnyKernel3 Ramdisk Mod Script
## osm0sis @ xda-developers

### AnyKernel setup
# global properties
properties() { '
kernel.string=OnePlus 13 GKI $KVER ($label)
do.devicecheck=0
do.modules=0
do.systemless=1
do.cleanup=1
do.cleanuponabort=0
device.name1=dodge
device.name2=PJZ110
device.name3=CPH2653
device.name4=CPH2655
device.name5=OP5D0DL1
supported.versions=
supported.patchlevels=
supported.vendorpatchlevels=
'; } # end properties

### AnyKernel install
## boot shell variables
BLOCK=boot;
IS_SLOT_DEVICE=1;
RAMDISK_COMPRESSION=auto;
PATCH_VBMETA_FLAG=auto;

# import functions/variables and setup patching - see for reference (DO NOT REMOVE)
. tools/ak3-core.sh;

# boot install (GKI boot partition has no ramdisk; kernel Image carries zstd driver layer + cmdline)
split_boot;
flash_boot;
## end boot install
$extra_script
EOF

	rm -f "$out_zip"
	(cd "$dir" && zip -r9 -q "$out_zip" .)
	ls -lh "$out_zip"
}

OUT_CLEAN="$ROOT/out/AnyKernel3-OP13-$KVER-Clean.zip"
build_zip "clean" "Clean / NoMount + tmpfs xattr + Gamepad FF" "$OUT_CLEAN" ""

if [ -f "$KSU_KO" ] && [ -f "$KSUD_BIN" ]; then
	KSU_HOOK='
### Official KernelSU LKM init_boot auto-patch
ui_print " ";
ui_print "Patching active init_boot with matched official KernelSU LKM...";
chmod 755 "$home/tools/ksud" "$home/tools/magiskboot" 2>/dev/null;
if PATH="$home/tools:$PATH" "$home/tools/ksud" boot-patch \
	--module "$home/kernelsu.ko" \
	--partition init_boot \
	--kmi android17-6.18 \
	--flash; then
	ui_print "init_boot patched and flashed with official KernelSU LKM!";
else
	abort "Failed to patch init_boot with KernelSU LKM! boot was flashed; please patch init_boot manually.";
fi;
'
	OUT_KSU="$ROOT/out/AnyKernel3-OP13-$KVER-KSU-LKM.zip"
	build_zip "ksu-lkm" "KSU-LKM / NoMount + tmpfs xattr + Gamepad FF" "$OUT_KSU" "$KSU_HOOK"
else
	echo "build_ak3: skipping KSU-LKM zip (missing $KSU_KO or $KSUD_BIN)"
fi

rm -rf "$STAGE"
