#!/usr/bin/env bash
# Research-only LZ4KD port: never modify the running capability-gap build.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/scripts/env.sh"
test "$(git -C "$C" rev-parse HEAD)" = 32ad3c73f56946fe24e5d5c8a52c197b171d0692
REPORT="$ROOT/out/charon-lz4kd"
mkdir -p "$REPORT"
bash "$ROOT/tools/prep_common.sh"
test -f "$C/mm/memcomp.c"
DONOR="$ROOT/src/charon-lz4kd-donor"
REV=4ee085a39e3c95e44c9cac7af040e83bf926e6fa
git init -q "$DONOR"
git -C "$DONOR" fetch --depth=1 https://github.com/SukiSU-Ultra/SukiSU_patch.git "$REV"
test "$(git -C "$DONOR" rev-parse FETCH_HEAD)" = "$REV"
mkdir -p "$C/lib/charon_lz4kd"
# Donor code is retrieved only in the isolated runner; no vendor source or
# compiled image is published by this workflow. Confirm licensing before release.
import() {
    local src="$1" dst="$2" expected="$3"
    test ! -e "$C/$dst"
    git -C "$DONOR" show "$REV:other/zram/lz4k/$src" > "$C/$dst"
    local actual
    actual=$(git -C "$C" hash-object "$C/$dst")
    test "$actual" = "$expected"
    printf '%s\t%s\t%s\n' "$REV" "$actual" "$dst" >> "$REPORT/donor.tsv"
}
: > "$REPORT/donor.tsv"
import include/linux/lz4kd.h include/linux/lz4kd.h cef922d1e1d4f600f1a2aa1e1a0604955e90d873
import lib/lz4kd/lz4kd_encode.c lib/charon_lz4kd/lz4kd_encode.c 37ca9243ef042bd4d9566cb2d9bf29129fb1ff81
import lib/lz4kd/lz4kd_decode.c lib/charon_lz4kd/lz4kd_decode.c e3829eaa604982418659021710d6876b70148a30
import lib/lz4kd/lz4kd_private.h lib/charon_lz4kd/lz4kd_private.h 63b62f044ba14d0f6a97ed094022ce21565a26aa
import lib/lz4kd/lz4kd_encode_private.h lib/charon_lz4kd/lz4kd_encode_private.h becb1beeb9d0f6bdbe57dc070068b47020c320f3
printf 'obj-y += lz4kd_encode.o lz4kd_decode.o\n' > "$C/lib/charon_lz4kd/Makefile"
printf '\nobj-$(CONFIG_CRYPTO_CHARON_LZ4KD) += charon_lz4kd/\n' >> "$C/lib/Makefile"
printf '\nobj-$(CONFIG_CRYPTO_CHARON_LZ4KD) += charon_lz4kd.o\nobj-$(CONFIG_CHARON_LZ4KD_KUNIT_TEST) += charon_lz4kd_test.o\n' >> "$C/crypto/Makefile"
cat >> "$C/crypto/Kconfig" <<'KCONFIG'

config CRYPTO_CHARON_LZ4KD
	bool "Charon experimental plain LZ4KD compressor"
	depends on CRYPTO && ARM64_4K_PAGES && MEMCOMP
	select CRYPTO_ALGAPI
	select CRYPTO_ACOMP2
	default n
	help
	  Research-only single-page synchronous compression provider.
	  Does not select a compressor, add deduplication, or enable ZRAM.

config CHARON_LZ4KD_KUNIT_TEST
	bool "Charon LZ4KD acomp research tests"
	depends on CRYPTO_CHARON_LZ4KD && KUNIT=y
	default n
KCONFIG
test ! -e "$C/crypto/charon_lz4kd.c"
test ! -e "$C/crypto/charon_lz4kd_test.c"
cp "$ROOT/tools/charon_lz4kd.c" "$C/crypto/"
cp "$ROOT/tools/charon_lz4kd_test.c" "$C/crypto/"
bash "$ROOT/tools/config_gki.sh" "$C" "$O"
cp "$O/.config" "$REPORT/baseline.config"
"$C/scripts/config" --file "$O/.config" -e CRYPTO_CHARON_LZ4KD -e KUNIT -e CHARON_LZ4KD_KUNIT_TEST
"${KMAKE[@]}" olddefconfig > "$REPORT/olddefconfig.log" 2>&1
cp "$O/.config" "$REPORT/research.config"
for c in CRYPTO_CHARON_LZ4KD KUNIT CHARON_LZ4KD_KUNIT_TEST MEMCOMP ARM64_4K_PAGES; do
    grep -qx "CONFIG_$c=y" "$O/.config" || { echo "missing CONFIG_$c"; exit 1; }
done
grep -qx 'CONFIG_MEMCOMP_DEFAULT_COMPRESSOR="lz4"' "$O/.config"
! grep -Eq '^CONFIG_(ZRAM|ZSWAP)=[ym]' "$O/.config"
grep -qx 'CONFIG_MEMCOMP=y' "$REPORT/baseline.config"
# The kernel build uses the same LLVM/toolchain and original memcomp API.
# KUnit is deliberately present only in this isolated, non-flashable research run.
"${KMAKE[@]}" "${AFDO[@]}" -j"$J" lib/charon_lz4kd/ crypto/charon_lz4kd.o crypto/charon_lz4kd_test.o mm/memcomp.o > "$REPORT/objects.log" 2>&1 || { tail -80 "$REPORT/objects.log"; exit 1; }
for o in lib/charon_lz4kd/lz4kd_encode.o lib/charon_lz4kd/lz4kd_decode.o crypto/charon_lz4kd.o crypto/charon_lz4kd_test.o mm/memcomp.o; do
    test -s "$O/$o"
    sha256sum "$O/$o" >> "$REPORT/object-hashes.txt"
done
echo "KBUILD_OBJECTS_OK; KUnit compiled, NOT executed." | tee "$REPORT/result.txt"
