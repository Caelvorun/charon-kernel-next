#!/usr/bin/env bash
# Isolated SDDC transaction-core Kbuild; no active memcomp ownership hooks.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
bash "$ROOT/tools/charon_lz4kd_build.sh"
. "$ROOT/scripts/env.sh"
REPORT="$ROOT/out/charon-sddc"
mkdir -p "$REPORT" "$C/mm/charon_sddc"
DONOR="$ROOT/src/charon-sddc-donor"
REV=18ffc5d59127508182f589b3d12cd9201350c7d4
git init -q "$DONOR"
git -C "$DONOR" fetch --depth=1 https://github.com/Zhanfg/Charon.git "$REV"
test "$(git -C "$DONOR" rev-parse FETCH_HEAD)" = "$REV"
: > "$REPORT/donor.tsv"
while read -r name hash; do
    git -C "$DONOR" show "$REV:drivers/block/zram/$name" > "$C/mm/charon_sddc/$name"
    test "$(git -C "$C" hash-object "$C/mm/charon_sddc/$name")" = "$hash"
    printf '%s\t%s\t%s\n' "$REV" "$hash" "$name" >> "$REPORT/donor.tsv"
done <<'FILES'
charon_sddc_delta.h 5688d939b87cadb372a79f435fb30dec5b64863c
charon_sddc_delta.c 220431292004ed8c099df269e26dffd939ce0679
charon_sddc_signature.h bcb84191d9ccc56b875dd1d56d522034215806ff
charon_sddc_signature.c 82d4280334dfcf4aac433dcb54eeaa22e1c1b3bc
charon_sddc_pool.h 250ff73e6e56d59a62aecda822ed6b96c441159a
charon_sddc_pool.c 91c7b1b324f7d9f258a9357009b715a07a36113d
charon_sddc_record.h 2c1aaa0e855a2b9fef6051eabcf4ba6e0adc1514
charon_sddc_record.c 8e63b7c85e2a187e76e547993ad08cb15b174df9
charon_sddc_record_test.c 6a06bdcb9d45b2000cfefdfc94325660bab9d85c
FILES
# Remove the old ZRAM-only transform dependency. The record now delegates
# full-page decode to a supplied codec, checks immutable base generation/CRC,
# and validates SDC1 before returning an output page.
python3 - "$C/mm/charon_sddc" <<'PY'
from pathlib import Path
import sys
p = Path(sys.argv[1])
h = p / "charon_sddc_record.h"
s = h.read_text()
s = s.replace("struct crypto_comp;", "struct sddc_codec;")
a = s.index("int charon_sddc_record_read(")
b = s.index("/* Caller holds slot lock.", a)
s = s[:a] + """int charon_sddc_record_read(struct charon_sddc_record *record,
              const struct sddc_codec *codec, u8 *raw, u8 *scratch, u8 *page);
""" + s[b:]
h.write_text(s)
c = p / "charon_sddc_record.c"
s = c.read_text().replace('#include "charon_sddc_lz4kd.h"', '#include <linux/crc32.h>')
a = s.index("int charon_sddc_record_read(")
b = s.index("struct charon_sddc_record *charon_sddc_slot_snapshot", a)
s = s[:a] + """int charon_sddc_record_read(struct charon_sddc_record *record,
              const struct sddc_codec *codec, u8 *raw, u8 *scratch, u8 *page)
{
    unsigned int len;
    u32 crc;
    u64 gen;
    const u8 *payload;
    int ret;

    if (!record || !codec || !codec->decompress || !raw || !scratch || !page)
        return -EINVAL;
    payload = charon_sddc_base_payload(record->base, &len, &crc, &gen);
    if (gen != record->base_generation ||
        !charon_sddc_base_matches(record->base, record->domain, gen))
        return -ESTALE;
    ret = codec->decompress(codec->ctx, payload, len, raw);
    if (ret)
        return ret;
    if ((crc32_le(~0U, raw, SDDC_PAGE_SIZE) ^ ~0U) != crc)
        return -EIO;
    return charon_sddc_decode(raw, codec, record->frame, record->len,
                             scratch, page);
}

""" + s[b:]
c.write_text(s)
PY
cp "$ROOT/tools/charon_mc_sddc."{c,h} "$ROOT/tools/charon_mc_sddc_test.c" "$C/mm/charon_sddc/"
# Reuse original 6.6 transient frame and pack format, not its ZRAM I/O.
ZMS_REV=469503c6da10f48f3938fca29db17a8fe6d6a4f7
git -C "$DONOR" fetch --depth=1 https://github.com/Zhanfg/Charon.git "$ZMS_REV"
test "$(git -C "$DONOR" rev-parse FETCH_HEAD)" = "$ZMS_REV"
while read -r name hash; do
    git -C "$DONOR" show "$ZMS_REV:drivers/block/zram/$name" > "$C/mm/charon_sddc/$name"
    test "$(git -C "$C" hash-object "$C/mm/charon_sddc/$name")" = "$hash"
    printf '%s\t%s\t%s\n' "$ZMS_REV" "$hash" "$name" >> "$REPORT/donor.tsv"
    sed -i 's|<asm/unaligned.h>|<linux/unaligned.h>|' "$C/mm/charon_sddc/$name"
done <<'ZMS_FILES'
charon_wb_frame.h 5856ffa205bc4587aeadfaa15b9fbd9338e2c073
charon_wb_pack.h 08208b49ae691a1f34242b9cf8b4e2c03addd615
ZMS_FILES
cp "$ROOT/tools/charon_mc_zms_policy_test.c" "$ROOT/tools/charon_mc_zms_txn_test.c" "$C/mm/charon_sddc/"

cat > "$C/mm/charon_sddc/Makefile" <<'MAKE'
obj-y += charon_sddc_delta.o charon_sddc_signature.o charon_sddc_pool.o charon_sddc_record.o charon_mc_sddc.o
obj-$(CONFIG_CHARON_MC_SDDC_KUNIT_TEST) += charon_sddc_record_test.o charon_mc_sddc_test.o charon_mc_zms_policy_test.o charon_mc_zms_txn_test.o
MAKE
printf '\nobj-$(CONFIG_CHARON_MC_SDDC) += charon_sddc/\n' >> "$C/mm/Makefile"
cat >> "$C/mm/Kconfig" <<'KCONFIG'

config CHARON_MC_SDDC
	bool "Charon experimental memcomp SDDC transaction library"
	depends on MEMCOMP && CRYPTO_CHARON_LZ4KD && ARM64_4K_PAGES
	select CRC32
	default n
	help
	  Isolated research library, no active reclaim hooks.

config CHARON_MC_SDDC_KUNIT_TEST
	bool "Charon memcomp SDDC transaction tests"
	depends on CHARON_MC_SDDC && KUNIT=y
	default n
KCONFIG
"$C/scripts/config" --file "$O/.config" -e CHARON_MC_SDDC -e CHARON_MC_SDDC_KUNIT_TEST
"${KMAKE[@]}" olddefconfig > "$REPORT/olddefconfig.log" 2>&1
cp "$O/.config" "$REPORT/research.config"
for c in CHARON_MC_SDDC CHARON_MC_SDDC_KUNIT_TEST MEMCOMP CRYPTO_CHARON_LZ4KD KUNIT; do
    grep -qx "CONFIG_$c=y" "$O/.config"
done
grep -qx 'CONFIG_MEMCOMP_DEFAULT_COMPRESSOR="lz4"' "$O/.config"
! grep -Eq '^CONFIG_(ZRAM|ZSWAP)=[ym]' "$O/.config"
"${KMAKE[@]}" "${AFDO[@]}" -j"$J" mm/charon_sddc/ > "$REPORT/objects.log" 2>&1 || { tail -100 "$REPORT/objects.log"; exit 1; }
for o in charon_sddc_delta charon_sddc_signature charon_sddc_pool charon_sddc_record charon_mc_sddc charon_sddc_record_test charon_mc_sddc_test charon_mc_zms_policy_test charon_mc_zms_txn_test; do
    test -s "$O/mm/charon_sddc/$o.o"
    sha256sum "$O/mm/charon_sddc/$o.o" >> "$REPORT/object-hashes.txt"
done
echo 'SDDC_OBJECTS_OK; no live memcomp hooks; KUnit not executed' | tee "$REPORT/result.txt"
