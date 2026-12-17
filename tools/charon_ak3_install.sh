#!/system/bin/sh
# AnyKernel3 transport; exact signed boot image, no repack and no init_boot writes.
properties() { '
kernel.string=Caelvorun Charon Next (experimental boot-only)
do.devicecheck=1
do.modules=0
do.systemless=0
do.cleanup=1
do.cleanuponabort=0
device.name1=dodge
device.name2=PJZ110
device.name3=CPH2653
device.name4=CPH2655
device.name5=OP5D0DL1
device.name6=sun
supported.versions=
supported.patchlevels=
supported.vendorpatchlevels=
'; }
ui_print() { printf 'ui_print %s\nui_print\n' "$*" >> "/proc/self/fd/$OUTFD"; }
abort() { ui_print "$*"; exit 1; }
digest() { sha256sum "$1" | awk '{print $1}'; }
partsize() { /system/bin/blockdev --getsize64 "$1" 2>/dev/null; }
[ "$(id -u)" = 0 ] || abort "Root required."
[ "$(getprop sys.boot_completed)" = 1 ] || abort "Android boot mode only."
[ ! -e /sbin/recovery ] && [ ! -e /system/bin/recovery ] || abort "Recovery installation disabled."
case "$(getprop ro.build.version.release)" in 16|17|16.*|17.*) ;; *) abort "Only Android 16/17 candidate builds."; esac
[ "$(getprop ro.boot.flash.locked)" = 0 ] && [ "$(getprop ro.boot.verifiedbootstate)" = orange ] || abort "Unlocked bootloader required."
slot=$(getprop ro.boot.slot_suffix)
case "$slot" in _a|_b) ;; *) abort "Cannot establish active slot."; esac
[ ! -d /postinstall/tmp ] || abort "OTA postinstall not supported."
boot="/dev/block/by-name/boot$slot"
init="/dev/block/by-name/init_boot$slot"
[ -b "$boot" ] && [ -b "$init" ] || abort "Missing exact active slot partitions."
[ "$(partsize "$boot")" = 100663296 ] || abort "Unexpected boot partition capacity."
[ "$(wc -c < "$AKHOME/boot-full.img" | tr -d ' ')" = 100663296 ] || abort "Unexpected image size."
expected=$(cat "$AKHOME/boot.sha256")
[ "$(digest "$AKHOME/boot-full.img")" = "$expected" ] || abort "Image checksum mismatch."
[ -d /data/adb ] || abort "Root backup directory unavailable."
umask 077
root=/data/adb/charon-backups
[ ! -L "$root" ] || abort "Unsafe backup directory."
mkdir -p "$root" || abort "Backup directory failed."
backup=$(mktemp -d "$root/boot-$slot-XXXXXXXX") || abort "Backup allocation failed."
for part in boot init_boot; do
  src="/dev/block/by-name/$part$slot"
  dd if="$src" of="$backup/$part.img" bs=1048576 || abort "Backup read failed: $part"
  [ "$(wc -c < "$backup/$part.img" | tr -d ' ')" = "$(partsize "$src")" ] || abort "Backup size mismatch."
  [ "$(digest "$src")" = "$(digest "$backup/$part.img")" ] || abort "Backup hash mismatch."
done
sync
original=$(digest "$backup/boot.img")
ui_print "Backup: $backup (copy off-device before reboot)"
[ "$(getprop ro.boot.slot_suffix)" = "$slot" ] || abort "Slot changed."
# Only boot on the currently running slot. Never write init_boot, vbmeta or vendor partitions.
if dd if="$AKHOME/boot-full.img" of="$boot" bs=1048576 && sync && [ "$(digest "$boot")" = "$expected" ]; then
  ui_print "Boot verified. init_boot untouched. Prepare matched LKM separately before reboot if needed."
  exit 0
fi
ui_print "Write/readback failed; restoring previous boot."
if dd if="$backup/boot.img" of="$boot" bs=1048576 && sync && [ "$(digest "$boot")" = "$original" ]; then
  abort "Original boot restored. Do not reboot into the new kernel."
fi
abort "RESTORE FAILED. DO NOT REBOOT. Restore boot from $backup using a verified recovery method."
