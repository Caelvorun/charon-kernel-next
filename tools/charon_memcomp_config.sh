#!/usr/bin/env bash
# charon_memcomp_config.sh: Emit memcomp live-hook runtime flags with strict defaults.
# Default backend remains LZ4; LZ4KD, SDDC, and ZMS are independently gated (default off).
# Security baseline (CFI, SHADOW_CALL_STACK, HARDENED_USERCOPY) is enforced fail-closed.
set -euo pipefail

LZ4KD="${CHARON_MEMCOMP_LZ4KD:-0}"
SDDC="${CHARON_MEMCOMP_SDDC:-0}"
ZMS="${CHARON_MEMCOMP_ZMS:-0}"
DEFAULT_COMP="${CHARON_MEMCOMP_DEFAULT:-lz4}"
CONF_OUT="${1:-}"

if [ "$DEFAULT_COMP" != "lz4" ]; then
  echo "charon_memcomp_config: default compressor must stay lz4 (got: $DEFAULT_COMP)" >&2
  exit 1
fi

for kv in "CHARON_MEMCOMP_LZ4KD=$LZ4KD" "CHARON_MEMCOMP_SDDC=$SDDC" "CHARON_MEMCOMP_ZMS=$ZMS"; do
  val="${kv#*=}"
  if [ "$val" != "0" ] && [ "$val" != "1" ]; then
    echo "charon_memcomp_config: invalid toggle $kv (expected 0 or 1)" >&2
    exit 1
  fi
done

if [ -n "$CONF_OUT" ]; then
  for sym in CFI SHADOW_CALL_STACK HARDENED_USERCOPY; do
    if grep -qE "^-d ${sym}$|^# CONFIG_${sym} is not set$" "$CONF_OUT" 2>/dev/null; then
      echo "charon_memcomp_config: forbidden hardening disable for $sym in $CONF_OUT" >&2
      exit 1
    fi
  done
fi

echo "CHARON_MEMCOMP_DEFAULT=lz4"
echo "CHARON_MEMCOMP_LZ4KD=$LZ4KD"
echo "CHARON_MEMCOMP_SDDC=$SDDC"
echo "CHARON_MEMCOMP_ZMS=$ZMS"
echo "CONFIG_ZRAM_DEF_COMP=lz4"
[ "$LZ4KD" = "1" ] && echo "CONFIG_CHARON_MEMCOMP_LZ4KD=m" || echo "# CONFIG_CHARON_MEMCOMP_LZ4KD is not set"
[ "$SDDC" = "1" ] && echo "CONFIG_CHARON_MEMCOMP_SDDC=y" || echo "# CONFIG_CHARON_MEMCOMP_SDDC is not set"
[ "$ZMS" = "1" ] && echo "CONFIG_CHARON_MEMCOMP_ZMS=y" || echo "# CONFIG_CHARON_MEMCOMP_ZMS is not set"
