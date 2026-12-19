#!/usr/bin/env bash
# First capability-gap batch against the exact uploaded AK3; experimental only.
# Selectively migrated from integration/ak3-61868-capability-gaps commit fcd9517 (no whole-branch merge).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/scripts/env.sh"
test "$(git -C "$C" rev-parse HEAD)" = 32ad3c73f56946fe24e5d5c8a52c197b171d0692
test -s "$O/.config"
REPORT="$ROOT/out/charon-gaps"
mkdir -p "$REPORT"
cp "$O/.config" "$REPORT/before.config"
# Keep one independently inspectable batch. Do not change the active root driver,
# hypervisor ownership, default TCP/IO scheduler or memory backend.
WANT=(SYSVIPC POSIX_MQUEUE IPC_NS USER_NS PID_NS CGROUP_DEVICE FHANDLE CHECKPOINT_RESTORE DEVTMPFS BRIDGE_NETFILTER MACVLAN IPVLAN NET_SCH_PIE MPTCP NF_TABLES VIRTIO_NET VIRTIO_MMIO VIRTIO_INPUT VHOST_NET NTFS3_FS)
PRESERVE=(CFI MODVERSIONS GENDWARFKSYMS MODULE_SIG SECURITY_SELINUX BPF_UNPRIV_DEFAULT_OFF MEMCOMP ZSMALLOC NOMOUNT FGETPRIORITY SCHED_CLASS_EXT DEBUG_INFO_BTF KVM GUNYAH VHOST_VSOCK NTSYNC WIREGUARD TUN NETFILTER_XT_TARGET_TPROXY XDP_SOCKETS MEMCG_V1 TMPFS_XATTR TMPFS_POSIX_ACL)
for c in "${PRESERVE[@]}"; do
  grep -qx "CONFIG_$c=y" "$REPORT/before.config" || { echo "::error::baseline drift: CONFIG_$c is not y"; exit 1; }
done
for c in "${WANT[@]}"; do
  "$C/scripts/config" --file "$O/.config" -e "$c"
done
# Android owns /dev initialization; do not request a boot-time automatic mount.
"$C/scripts/config" --file "$O/.config" -d DEVTMPFS_MOUNT
"${KMAKE[@]}" olddefconfig > "$REPORT/olddefconfig.log" 2>&1
cp "$O/.config" "$REPORT/after.config"
rc=0
diff -u "$REPORT/before.config" "$REPORT/after.config" > "$REPORT/config.diff" || rc=$?
[ "$rc" -le 1 ]
printf "symbol\tbefore\tafter\trequired\n" > "$REPORT/capability.tsv"
state() { grep -m1 -E "^(CONFIG_$1=|# CONFIG_$1 is not set)" "$2" | sed -E "s/^CONFIG_$1=//;s/^# CONFIG_$1 is not set$/n/" || echo absent; }
bad=0
for c in "${WANT[@]}" "${PRESERVE[@]}"; do
  old=$(state "$c" "$REPORT/before.config")
  new=$(state "$c" "$REPORT/after.config")
  printf "%s\t%s\t%s\ty\n" "$c" "$old" "$new" >> "$REPORT/capability.tsv"
  [ "$new" = y ] || { echo "::error::CONFIG_$c resolved to $new"; bad=1; }
done
for c in ZRAM ZSWAP DEVTMPFS_MOUNT; do
  new=$(state "$c" "$REPORT/after.config")
  [ "$new" = n ] || [ "$new" = absent ] || { echo "::error::CONFIG_$c unexpectedly enabled"; bad=1; }
done
for c in DEFAULT_TCP_CONG DEFAULT_NET_SCH CMDLINE LOCALVERSION; do
  [ "$(state "$c" "$REPORT/before.config")" = "$(state "$c" "$REPORT/after.config")" ] || { echo "::error::CONFIG_$c changed"; bad=1; }
done
cat "$REPORT/capability.tsv"
test "$bad" = 0
