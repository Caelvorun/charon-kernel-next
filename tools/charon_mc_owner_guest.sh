#!/usr/bin/env bash
# Full-link and QEMU guest test. Never publish a phone image from this lane.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
bash "$ROOT/tools/charon_mc_sddc_build.sh"
. "$ROOT/scripts/env.sh"
REPORT="$ROOT/out/charon-sddc-owner"
mkdir -p "$REPORT"
python3 "$ROOT/tools/charon_mc_owner_observer.py" "$C" | tee "$REPORT/observer.txt"
# Keep the exact ACK and memcomp patches but replace phone-only boot arguments
# with QEMU-specific configuration. This is NOT a device-compatible build.
"$C/scripts/config" --file "$O/.config" \
    -e ARM_AMBA -e SERIAL_AMBA_PL011 -e SERIAL_AMBA_PL011_CONSOLE \
    -e BLK_DEV_INITRD -e BINFMT_ELF -e PROC_FS -e SYSFS \
    -e DEVTMPFS -d DEVTMPFS_MOUNT \
    -e KUNIT -e CHARON_LZ4KD_KUNIT_TEST -e CRYPTO_CHARON_LZ4KD \
    -e CHARON_MC_SDDC -e CHARON_MC_SDDC_KUNIT_TEST -e CHARON_MC_SDDC_OBSERVER \
    -d CMDLINE_FORCE --set-str CMDLINE "" --set-str INITRAMFS_SOURCE ""
"${KMAKE[@]}" olddefconfig > "$REPORT/guest-olddefconfig.log" 2>&1
cp "$O/.config" "$REPORT/guest.config"
for c in ARM64_4K_PAGES SERIAL_AMBA_PL011 SERIAL_AMBA_PL011_CONSOLE BLK_DEV_INITRD BINFMT_ELF PROC_FS SYSFS KUNIT CHARON_LZ4KD_KUNIT_TEST CRYPTO_CHARON_LZ4KD MEMCOMP CHARON_MC_SDDC CHARON_MC_SDDC_KUNIT_TEST CHARON_MC_SDDC_OBSERVER; do
    grep -qx "CONFIG_$c=y" "$O/.config" || { echo "guest config missing $c"; exit 1; }
done
grep -qx 'CONFIG_MEMCOMP_DEFAULT_COMPRESSOR="lz4"' "$O/.config"
! grep -Eq '^CONFIG_(ZRAM|ZSWAP)=[ym]' "$O/.config"
"${KMAKE[@]}" "${AFDO[@]}" -j"$J" Image > "$REPORT/full-link.log" 2>&1 || {
    tail -100 "$REPORT/full-link.log"; exit 1;
}
test -s "$O/vmlinux"
test -s "$O/arch/arm64/boot/Image"
sha256sum "$O/vmlinux" "$O/arch/arm64/boot/Image" > "$REPORT/guest-image-hashes.txt"
echo FULL_LINK_OK | tee "$REPORT/link-result.txt"
# Separate initramfs, no OEM blobs, no host secrets.
GUEST="$ROOT/out/charon-lz4kd-initramfs"
mkdir -p "$GUEST"/{dev,proc,sys}
aarch64-linux-gnu-gcc -static -O2 -Wall -Wextra -Werror \
    "$ROOT/tools/charon_mc_owner_guest.c" -o "$GUEST/init"
file "$GUEST/init" > "$REPORT/init-binary.txt"
# An explicit console node lets PID1 emit the acceptance markers.
sudo mknod -m 600 "$GUEST/dev/console" c 5 1
sudo mknod -m 666 "$GUEST/dev/null" c 1 3
(cd "$GUEST" && find . -print0 | sort -z | cpio --null -o -H newc --owner=0:0) > "$ROOT/out/charon-lz4kd-initramfs.cpio"
qemu-system-aarch64 --version > "$REPORT/qemu-version.txt"
fail=0
for alg in lz4 lz4kd; do
    log="$REPORT/guest-$alg.log"
    rc=0
    timeout 600 qemu-system-aarch64 -machine virt,gic-version=3 -cpu max \
        -accel tcg,thread=multi -smp 2 -m 1536 -nographic -monitor none \
        -no-reboot -kernel "$O/arch/arm64/boot/Image" \
        -initrd "$ROOT/out/charon-lz4kd-initramfs.cpio" \
        -append "console=ttyAMA0 earlycon=pl011,0x9000000 rdinit=/init nokaslr panic=-1 loglevel=7 kunit.enable=1 kunit.filter_glob=charon-* memcomp.compressor=$alg" \
        > "$log" 2>&1 || rc=$?
    printf '%s qemu_exit=%s\n' "$alg" "$rc" | tee -a "$REPORT/guest-result.txt"
    # Do not equate boot, suite registration, or raw-only stores with success.
    if [ "$rc" = 0 ] && \
       grep -Eq '(^|[[:space:]])ok [0-9]+ -? ?charon-lz4kd-acomp([[:space:]]|$)' "$log" && \
       grep -Eq '(^|[[:space:]])ok [0-9]+ -? ?charon_lz4kd_roundtrip([[:space:]]|$)' "$log" && \
       grep -Eq '(^|[[:space:]])ok [0-9]+ -? ?charon-memcomp-sddc([[:space:]]|$)' "$log" && \
       grep -Eq '(^|[[:space:]])ok [0-9]+ -? ?charon-sddc-record([[:space:]]|$)' "$log" && \
       grep -Eq '(^|[[:space:]])ok [0-9]+ -? ?alias_delta_transactions([[:space:]]|$)' "$log" && \
       grep -Eq '(^|[[:space:]])ok [0-9]+ -? ?charon-zms-policy([[:space:]]|$)' "$log" && \
       grep -Eq '(^|[[:space:]])ok [0-9]+ -? ?codec_pack_roundtrip([[:space:]]|$)' "$log" && \
       grep -Fq CHARON_POLICY "$log" && \
       grep -Eq '(^|[[:space:]])ok [0-9]+ -? ?charon-zms-transaction([[:space:]]|$)' "$log" && \
       grep -Eq '(^|[[:space:]])ok [0-9]+ -? ?transaction_rollback([[:space:]]|$)' "$log" && \
       grep -Fq CHARON_ZMS_TXN "$log" && \
       grep -Fq CHARON_NATIVE_OWNER_PASS "$log" && \
       ! grep -Eq 'not ok [0-9]+|Kernel panic|BUG:|CHARON_CORRUPTION|CHARON_MEMCOMP_GUEST_FAIL' "$log" && \
       grep -Fq "CHARON_COMPRESSOR requested=$alg actual=$alg" "$log" && \
       grep -Fq "CHARON_RESTORE bytes=33554432 exact=1" "$log" && \
       grep -Fq CHARON_MEMCOMP_GUEST_PASS "$log"; then
        echo "$alg KUNIT_SDDC_AND_NATIVE_OWNER_GUEST_OK" | tee -a "$REPORT/guest-result.txt"
    else
        echo "$alg GUEST_NOT_ACCEPTED" | tee -a "$REPORT/guest-result.txt"
        tail -100 "$log"
        fail=1
    fi
done
test "$fail" = 0
