"""Offline simulation tests for tools/charon_ak3_install.sh.

Runs the real installer script inside a temporary sandbox with mocked Android
properties, block devices, and optional dd fault injection. Does NOT claim
physical device validation.
"""
from __future__ import annotations

import hashlib
import os
import pathlib
import shutil
import stat
import subprocess
import tempfile
import unittest

BOOT_SIZE = 100_663_296  # 96 MiB (OnePlus 13 / SM8750)
INIT_BOOT_SIZE = 8 * 1024 * 1024  # 8 MiB
SCRIPT_PATH = pathlib.Path(__file__).with_name("charon_ak3_install.sh")
REAL_DD = shutil.which("dd") or "/usr/bin/dd"


def _sha256(path: pathlib.Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _write_marker_image(path: pathlib.Path, size: int, marker: bytes) -> str:
    with path.open("wb") as f:
        f.write(marker)
        f.truncate(size)
    return _sha256(path)


def _make_exe(path: pathlib.Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


class CharonAk3InstallSimTests(unittest.TestCase):
    def _run_sim(
        self,
        *,
        slot: str = "_a",
        uid: str = "0",
        boot_completed: str = "1",
        release: str = "17",
        flash_locked: str = "0",
        verified_state: str = "orange",
        recovery_exists: bool = False,
        postinstall_exists: bool = False,
        boot_part_size: int = BOOT_SIZE,
        candidate_size: int = BOOT_SIZE,
        tamper_sha: bool = False,
        backup_symlink: bool = False,
        fault_mode: str = "",
        slot_after_backup: str | None = None,
    ) -> dict:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            dev_dir = root / "dev" / "block" / "by-name"
            dev_dir.mkdir(parents=True)
            data_adb = root / "data" / "adb"
            data_adb.mkdir(parents=True)
            akhome = root / "akhome"
            akhome.mkdir()
            bin_dir = root / "bin"
            bin_dir.mkdir()
            sbin_dir = root / "sbin"
            sbin_dir.mkdir()
            sys_bin_dir = root / "system" / "bin"
            sys_bin_dir.mkdir(parents=True)
            postinstall_dir = root / "postinstall"
            postinstall_dir.mkdir()

            if recovery_exists:
                (sbin_dir / "recovery").write_text("", encoding="utf-8")
            if postinstall_exists:
                (postinstall_dir / "tmp").mkdir()
            if backup_symlink:
                target = root / "evil-target"
                target.mkdir()
                (data_adb / "charon-backups").symlink_to(target)

            target_slot = slot if slot in ("_a", "_b") else "_a"
            other_slot = "_b" if target_slot == "_a" else "_a"

            boot_file = dev_dir / f"boot{target_slot}"
            init_file = dev_dir / f"init_boot{target_slot}"
            other_boot_file = dev_dir / f"boot{other_slot}"

            orig_boot_sha = _write_marker_image(boot_file, boot_part_size, b"STOCK-BOOT-" + target_slot.encode())
            orig_init_sha = _write_marker_image(init_file, INIT_BOOT_SIZE, b"STOCK-INIT-" + target_slot.encode())
            other_boot_sha = _write_marker_image(other_boot_file, BOOT_SIZE, b"OTHER-BOOT-" + other_slot.encode())

            cand_file = akhome / "boot-full.img"
            cand_sha = _write_marker_image(cand_file, candidate_size, b"CHARON-618-CANDIDATE")
            (akhome / "boot.sha256").write_text(
                ("0" * 64 if tamper_sha else cand_sha) + "\n",
                encoding="utf-8",
            )

            out_log = root / "ui.log"
            out_log.write_text("", encoding="utf-8")

            state_file = root / "slot_reads"
            state_file.write_text("0\n", encoding="utf-8")

            _make_exe(bin_dir / "id", f"#!/bin/sh\necho {uid}\n")
            _make_exe(
                bin_dir / "getprop",
                f"""#!/bin/sh
case "$1" in
  sys.boot_completed) echo '{boot_completed}' ;;
  ro.build.version.release) echo '{release}' ;;
  ro.boot.flash.locked) echo '{flash_locked}' ;;
  ro.boot.verifiedbootstate) echo '{verified_state}' ;;
  ro.boot.slot_suffix)
    n=$(cat '{state_file}')
    echo $((n + 1)) > '{state_file}'
    if [ "$n" -ge 1 ] && [ -n '{slot_after_backup or ""}' ]; then
      echo '{slot_after_backup or ""}'
    else
      echo '{slot}'
    fi
    ;;
  *) echo "" ;;
esac
""",
            )
            _make_exe(
                bin_dir / "blockdev",
                """#!/bin/sh
if [ "$1" = "--getsize64" ]; then
  wc -c < "$2" | tr -d ' '
  exit 0
fi
exit 1
""",
            )
            _make_exe(bin_dir / "sync", "#!/bin/sh\nexit 0\n")

            if fault_mode:
                _make_exe(
                    bin_dir / "dd",
                    f"""#!/bin/sh
in=""
out=""
for arg in "$@"; do
  case "$arg" in
    if=*) in="${{arg#if=}}" ;;
    of=*) out="${{arg#of=}}" ;;
  esac
done
if [ "$in" = '{cand_file}' ]; then
  if [ '{fault_mode}' = "corrupt_write" ] || [ '{fault_mode}' = "double_fail" ]; then
    printf 'CORRUPTED' > "$out"
    exit 0
  fi
fi
if [ '{fault_mode}' = "double_fail" ] && [ "$out" = '{boot_file}' ]; then
  case "$in" in
    */boot.img) exit 1 ;;
  esac
fi
exec '{REAL_DD}' "$@"
""",
                )

            # Rewrite only absolute device/system paths inside a temp sandbox copy.
            src = SCRIPT_PATH.read_text(encoding="utf-8")
            replacements = [
                ("/proc/self/fd/$OUTFD", str(out_log)),
                ("/system/bin/blockdev", str(bin_dir / "blockdev")),
                ("/sbin/recovery", str(sbin_dir / "recovery")),
                ("/system/bin/recovery", str(sys_bin_dir / "recovery")),
                ("/postinstall/tmp", str(postinstall_dir / "tmp")),
                ("/dev/block/by-name/", str(dev_dir) + "/"),
                ("[ -d /data/adb ]", f'[ -d "{data_adb}" ]'),
                ("root=/data/adb/charon-backups", f'root="{data_adb / "charon-backups"}"'),
                ('[ -b "$boot" ] && [ -b "$init" ]', '[ -f "$boot" ] && [ -f "$init" ]'),
            ]
            patched = src
            for old, new in replacements:
                self.assertIn(old, patched, f"Expected anchor missing in installer script: {old}")
                patched = patched.replace(old, new)

            sim_script = root / "anykernel_sim.sh"
            sim_script.write_text(patched, encoding="utf-8")

            env = os.environ.copy()
            env["AKHOME"] = str(akhome)
            env["OUTFD"] = "9"
            env["PATH"] = f"{bin_dir}:{env.get('PATH', '/usr/bin:/bin')}"

            proc = subprocess.run(
                ["/bin/sh", str(sim_script)],
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )

            backups_root = data_adb / "charon-backups"
            backup_dirs = (
                list(backups_root.iterdir())
                if backups_root.exists() and not backups_root.is_symlink()
                else []
            )
            backup_ok = False
            if len(backup_dirs) == 1:
                bdir = backup_dirs[0]
                backup_ok = (
                    (bdir / "boot.img").is_file()
                    and (bdir / "init_boot.img").is_file()
                    and _sha256(bdir / "boot.img") == orig_boot_sha
                    and _sha256(bdir / "init_boot.img") == orig_init_sha
                )

            return {
                "returncode": proc.returncode,
                "ui": out_log.read_text(encoding="utf-8"),
                "stderr": proc.stderr,
                "orig_boot_sha": orig_boot_sha,
                "orig_init_sha": orig_init_sha,
                "other_boot_sha": other_boot_sha,
                "cand_sha": cand_sha,
                "final_boot_sha": _sha256(boot_file),
                "final_init_sha": _sha256(init_file),
                "final_other_boot_sha": _sha256(other_boot_file),
                "backup_count": len(backup_dirs),
                "backup_ok": backup_ok,
            }

    def test_happy_path_slot_a_and_slot_b(self):
        for slot in ("_a", "_b"):
            res = self._run_sim(slot=slot)
            self.assertEqual(res["returncode"], 0, res["ui"] + res["stderr"])
            self.assertTrue(res["backup_ok"])
            self.assertEqual(res["final_boot_sha"], res["cand_sha"])
            self.assertEqual(res["final_init_sha"], res["orig_init_sha"])
            self.assertEqual(res["final_other_boot_sha"], res["other_boot_sha"])
            self.assertIn("Boot verified. init_boot untouched.", res["ui"])

    def test_guard_rejections_leave_partitions_untouched(self):
        cases = [
            ("non_root", {"uid": "2000"}, "Root required."),
            ("not_boot_completed", {"boot_completed": "0"}, "Android boot mode only."),
            ("recovery_present", {"recovery_exists": True}, "Recovery installation disabled."),
            ("wrong_android", {"release": "15"}, "Only Android 16/17 candidate builds."),
            ("locked_bootloader", {"flash_locked": "1"}, "Unlocked bootloader required."),
            ("verified_green", {"verified_state": "green"}, "Unlocked bootloader required."),
            ("invalid_slot", {"slot": "_c"}, "Cannot establish active slot."),
            ("postinstall", {"postinstall_exists": True}, "OTA postinstall not supported."),
            ("wrong_part_size", {"boot_part_size": 64 * 1024 * 1024}, "Unexpected boot partition capacity."),
            ("wrong_image_size", {"candidate_size": 64 * 1024 * 1024}, "Unexpected image size."),
            ("sha_mismatch", {"tamper_sha": True}, "Image checksum mismatch."),
            ("backup_symlink", {"backup_symlink": True}, "Unsafe backup directory."),
            ("slot_changed", {"slot_after_backup": "_b"}, "Slot changed."),
        ]
        for name, kwargs, expected_msg in cases:
            with self.subTest(case=name):
                res = self._run_sim(**kwargs)
                self.assertEqual(res["returncode"], 1, f"{name} unexpectedly succeeded")
                self.assertIn(expected_msg, res["ui"])
                self.assertEqual(res["final_boot_sha"], res["orig_boot_sha"])
                self.assertEqual(res["final_init_sha"], res["orig_init_sha"])
                self.assertEqual(res["final_other_boot_sha"], res["other_boot_sha"])

    def test_rollback_on_corrupted_write(self):
        res = self._run_sim(fault_mode="corrupt_write")
        self.assertEqual(res["returncode"], 1)
        self.assertTrue(res["backup_ok"])
        self.assertEqual(res["final_boot_sha"], res["orig_boot_sha"])
        self.assertEqual(res["final_init_sha"], res["orig_init_sha"])
        self.assertIn("Original boot restored.", res["ui"])

    def test_double_failure_reports_restore_failed(self):
        res = self._run_sim(fault_mode="double_fail")
        self.assertEqual(res["returncode"], 1)
        self.assertTrue(res["backup_ok"])
        self.assertEqual(res["final_init_sha"], res["orig_init_sha"])
        self.assertIn("RESTORE FAILED. DO NOT REBOOT.", res["ui"])


if __name__ == "__main__":
    unittest.main()
