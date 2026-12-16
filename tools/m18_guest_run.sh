#!/usr/bin/env bash
# Separate research guest, never produce or upload a flashable boot image.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/scripts/env.sh"
REPORT="$ROOT/out/charon-lz4kd"
mkdir -p "$REPORT"
test -s "$REPORT/result.txt"
grep -Fqx 'KBUILD_OBJECTS_OK; KUnit compiled, NOT executed.' "$REPORT/result.txt"
test -s "$O/.config"
"$C/scripts/config" --file "$O/.config" \
    -e SERIAL_AMBA_PL011 -e SERIAL_AMBA_PL011_CONSOLE -e BLK_DEV_INITRD \
    -e RD_GZIP -e PROC_FS -e PROC_PAGE_MONITOR -e SYSFS -e BINFMT_ELF \
    -d CMDLINE_FORCE -d CMDLINE_EXTEND --set-str CMDLINE ""
"${KMAKE[@]}" olddefconfig > "$REPORT/guest-olddefconfig.log" 2>&1
cp "$O/.config" "$REPORT/guest.config"
for c in CRYPTO_CHARON_LZ4KD CHARON_LZ4KD_KUNIT_TEST KUNIT MEMCOMP \
    ARM64_4K_PAGES SERIAL_AMBA_PL011 SERIAL_AMBA_PL011_CONSOLE \
    BLK_DEV_INITRD RD_GZIP PROC_FS PROC_PAGE_MONITOR SYSFS BINFMT_ELF; do
    grep -qx "CONFIG_$c=y" "$O/.config" || { echo "guest missing CONFIG_$c"; exit 1; }
done
grep -qx 'CONFIG_MEMCOMP_DEFAULT_COMPRESSOR="lz4"' "$O/.config"
! grep -Eq '^CONFIG_(ZRAM|ZSWAP)=[ym]' "$O/.config"
"${KMAKE[@]}" "${AFDO[@]}" -j"$J" Image > "$REPORT/guest-link.log" 2>&1 || {
    tail -100 "$REPORT/guest-link.log"; exit 1;
}
test -s "$O/arch/arm64/boot/Image"
test -s "$O/vmlinux"
sha256sum "$O/arch/arm64/boot/Image" "$O/vmlinux" > "$REPORT/guest-image-hashes.txt"
echo FULL_ARM64_LINK_OK | tee "$REPORT/link-result.txt"
IR="$ROOT/out/m18-initramfs"
mkdir -p "$IR/dev" "$IR/proc" "$IR/sys"
aarch64-linux-gnu-gcc -O2 -Wall -Wextra -Werror -static "$ROOT/tools/m18_guest_init.c" -o "$IR/init"
sudo mknod -m 600 "$IR/dev/console" c 5 1
(cd "$IR" && sudo find . -print0 | sudo cpio --null -o --format=newc --owner=0:0 --quiet | gzip -1) > "$ROOT/out/m18-initramfs.cpio.gz"
qemu-system-aarch64 --version | head -1 > "$REPORT/qemu-version.txt"
for alg in lz4 lz4kd; do
    set +e
    timeout -k 15s 300s qemu-system-aarch64 -machine virt -cpu max -accel tcg,thread=multi \
        -smp 2 -m 1024 -display none -monitor none -serial stdio -no-reboot \
        -kernel "$O/arch/arm64/boot/Image" -initrd "$ROOT/out/m18-initramfs.cpio.gz" \
        -append "console=ttyAMA0 earlycon=pl011,0x09000000 rdinit=/init panic=-1 kunit.enable=1 kunit.filter_glob=charon-lz4kd-acomp memcomp.compressor=$alg" \
        > "$REPORT/qemu-$alg.log" 2>&1
    rc=$?
    set -e
    printf '%s\n' "$rc" > "$REPORT/qemu-$alg.exit"
    tail -60 "$REPORT/qemu-$alg.log"
done
python3 - "$REPORT" <<'PY'
import pathlib,re,sys,json
p=pathlib.Path(sys.argv[1])
out={}
for alg in ("lz4","lz4kd"):
    s=(p/f"qemu-{alg}.log").read_text(errors="replace").replace("\r","")
    ok_suite=bool(re.search(r"(?m)^\s*(?:\[[^\]\n]*\]\s*)?ok\s+\d+\s+(?:-\s*)?charon-lz4kd-acomp\s*$",s))
    ok_case=bool(re.search(r"(?m)^\s*(?:\[[^\]\n]*\]\s*)?ok\s+\d+\s+(?:-\s*)?charon_lz4kd_roundtrip\s*$",s))
    fail=bool(re.search(r"(?m)\bnot ok\b|M18_GUEST_FAIL|Kernel panic|BUG:|Oops:|KASAN:",s))
    name=f"M18_COMPRESSOR {alg}\n" in s
    exact="M18_EXACT_BYTES 33554432" in s
    guest="M18_GUEST_PASS pageout and byte-exact fault-in" in s
    rc=int((p/f"qemu-{alg}.exit").read_text().strip())
    out[alg]=dict(kunit_suite=ok_suite,kunit_roundtrip=ok_case,correct_compressor=name,
                  exact_32mib=exact,pageout_faultin=guest,no_failure=not fail,exit_code=rc,
                  passed=ok_suite and ok_case and name and exact and guest and not fail and rc==0)
(p/"guest-verdict.json").write_text(json.dumps(out,indent=2)+"\n")
print(json.dumps(out,indent=2))
if not all(x["passed"] for x in out.values()): sys.exit(1)
PY
echo 'GUEST_KUNIT_AND_MEMCOMP_PASS; QEMU only, not device acceptance.' | tee "$REPORT/guest-result.txt"
