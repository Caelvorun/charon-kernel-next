import argparse
import hashlib
import json
import os
import pathlib
import struct
import subprocess
import tempfile
import unittest
from unittest import mock
import zipfile

import charon_ak3_package as pkg
from charon_boot_gate import compare_boot_against_stock, inspect_boot_image


def _make_boot(
    path: pathlib.Path,
    size: int = pkg.SIZE,
    kernel_bytes: int = 4096,
    os_ver_field: int = ((16 << 14) << 11) | ((26 << 4) | 11),
    header_version: int = 4,
    original_bytes: int | None = None,
    vbmeta_offset: int | None = None,
    vbmeta_bytes: int = 256,
) -> None:
    payload = 4096 + ((kernel_bytes + 4095) // 4096) * 4096
    orig = payload if original_bytes is None else original_bytes
    vboff = orig if vbmeta_offset is None else vbmeta_offset
    with path.open("wb") as f:
        f.truncate(size)
        f.write(b"ANDROID!" + struct.pack("<4I", kernel_bytes, 0, os_ver_field, 1584))
        f.seek(40)
        f.write(struct.pack("<I", header_version))
        f.seek(4096 + 56)
        f.write(b"ARM\x64")
        f.seek(vboff)
        f.write(b"AVB0")
        f.seek(size - 64)
        f.write(struct.pack(">4sIIQQQ", b"AVBf", 1, 0, orig, vboff, vbmeta_bytes))


class ImageAndGateTests(unittest.TestCase):
    def test_image_capacity_and_rejections(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "boot.img"
            # Realistic 84.7 MB kernel inside 96 MiB slot (exceeds 64 MiB legacy slot)
            _make_boot(p, kernel_bytes=84_732_416)
            info = pkg.inspect_boot(p)
            self.assertEqual(info["kernel_bytes"], 84_732_416)
            self.assertTrue(info["exceeds_64mib_legacy_slot"])
            self.assertGreater(info["free_after_vbmeta_bytes"], 0)
            self.assertEqual(info["os_patch_level"], "2026-11")

            with p.open("r+b") as f:
                f.seek(40)
                f.write(struct.pack("<I", 3))
            with self.assertRaises(ValueError):
                pkg.inspect_boot(p)

            with p.open("r+b") as f:
                f.seek(40)
                f.write(struct.pack("<I", 4))
                f.seek(pkg.SIZE - 64)
                f.write(b"BAD!")
            with self.assertRaises(ValueError):
                pkg.inspect_boot(p)

            with p.open("r+b") as f:
                f.truncate(64 * 1024 * 1024)
            with self.assertRaises(ValueError):
                pkg.inspect_boot(p)

    def test_stock_ota_comparison_gate(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "boot.img"
            cand_spl = ((16 << 14) << 11) | ((26 << 4) | 12)  # 2026-12
            _make_boot(p, kernel_bytes=84_732_416, os_ver_field=cand_spl)
            cand = inspect_boot_image(p)

            stock_same = {
                "partitions": {
                    "boot": {
                        "bytes": pkg.SIZE,
                        "header_version": 4,
                        "kernel_bytes": 50_000_000,
                        "ramdisk_bytes": 0,
                        "os_version_field": cand_spl,
                    },
                    "init_boot": {"bytes": 8 * 1024 * 1024},
                }
            }
            res = compare_boot_against_stock(cand, stock_same)
            self.assertEqual(res["patch_level_relation"], "equal")
            self.assertTrue(res["stock_has_init_boot"])

            # Older stock SPL triggers keystore upgrade warning
            older_spl = ((16 << 14) << 11) | ((26 << 4) | 11)  # 2026-11
            stock_older = json.loads(json.dumps(stock_same))
            stock_older["partitions"]["boot"]["os_version_field"] = older_spl
            res_newer = compare_boot_against_stock(cand, stock_older)
            self.assertEqual(res_newer["patch_level_relation"], "candidate_newer_keystore_upgrade_risk")
            self.assertTrue(any("keystore SPL" in w for w in res_newer["warnings"]))

            # Newer stock SPL (candidate downgrade) must fail hard
            newer_spl = ((16 << 14) << 11) | ((27 << 4) | 1)  # 2027-01
            stock_newer = json.loads(json.dumps(stock_same))
            stock_newer["partitions"]["boot"]["os_version_field"] = newer_spl
            with self.assertRaises(ValueError):
                compare_boot_against_stock(cand, stock_newer)

            # 64 MiB stock partition mismatch must fail hard
            stock_64m = json.loads(json.dumps(stock_same))
            stock_64m["partitions"]["boot"]["bytes"] = 64 * 1024 * 1024
            with self.assertRaises(ValueError):
                compare_boot_against_stock(cand, stock_64m)

    def test_select_trust_and_artifact_guards(self):
        base_run = {
            "status": "completed",
            "conclusion": "success",
            "name": pkg.BUILD_NAME,
            "path": pkg.WORKFLOW,
            "head_branch": pkg.BRANCH,
            "head_sha": "a" * 40,
            "head_repository": {"id": 1},
            "repository": {"id": 1},
            "event": "push",
        }
        good_artifacts = {"artifacts": [{"id": 99, "name": "charon-61868-capability-gaps-123", "expired": False}]}

        with tempfile.TemporaryDirectory() as d:
            old_cwd = os.getcwd()
            os.chdir(d)
            gh_out = pathlib.Path(d) / "gh_out"
            try:
                env = {"GITHUB_REPOSITORY": "Caelvorun/charon-kernel-next", "BUILD_RUN": "50102081287", "GITHUB_OUTPUT": str(gh_out)}
                with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(
                    pkg, "gh", side_effect=[base_run, good_artifacts]
                ):
                    pkg.select()
                self.assertIn("artifact=charon-61868-capability-gaps-123", gh_out.read_text())

                # Reject failed run, wrong branch, external fork, expired artifact, duplicate artifacts
                bad_cases = [
                    [{**base_run, "conclusion": "failure"}],
                    [{**base_run, "head_branch": "other"}],
                    [{**base_run, "head_repository": {"id": 2}}],
                    [base_run, {"artifacts": [{"id": 99, "name": "charon-61868-capability-gaps-123", "expired": True}]}],
                    [base_run, {"artifacts": [
                        {"id": 1, "name": "charon-61868-capability-gaps-1", "expired": False},
                        {"id": 2, "name": "charon-61868-capability-gaps-2", "expired": False},
                    ]}],
                ]
                for responses in bad_cases:
                    with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(
                        pkg, "gh", side_effect=responses
                    ):
                        with self.assertRaises(ValueError):
                            pkg.select()
            finally:
                os.chdir(old_cwd)

    def test_offline_package_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = pathlib.Path(d)
            old_cwd = os.getcwd()
            os.chdir(tmp)
            try:
                src = tmp / "input"
                (src / "gki").mkdir(parents=True)
                release = "6.18.68-android17-0-gcharon"
                (src / "gki/kernel.release").write_text(release + "\n")
                boot = src / "boot-full.img"
                _make_boot(boot, kernel_bytes=4096)
                boot_sha = pkg.sha(boot)
                (src / "boot-full.img.sha256").write_text(f"{boot_sha}  boot-full.img\n")
                # Minimal AArch64 ELF LKM with matching vermagic
                elf = bytearray(64)
                elf[:6] = b"\x7fELF\x02\x01"
                struct.pack_into("<H", elf, 18, 183)
                (src / "android17-6.18_kernelsu.ko").write_bytes(bytes(elf) + b"\x00vermagic=" + release.encode() + b" SMP\x00")

                ak3 = tmp / "ak3"
                (ak3 / "META-INF/com/google/android").mkdir(parents=True)
                (ak3 / "tools").mkdir()
                (ak3 / "META-INF/com/google/android/update-binary").write_text("#!/sbin/sh\n")
                (ak3 / "tools/ak3-core.sh").write_text("# core\n")
                (ak3 / "LICENSE").write_text("GPL\n")

                fake_avb = tmp / "avbtool.py"
                fake_avb.write_text("import sys; sys.exit(0)\n")
                (tmp / "source.json").write_text(json.dumps({"repository": "Caelvorun/charon-kernel-next", "run": 1, "commit": "a" * 40, "artifact_id": 1}))

                stock_rep = tmp / "stock.json"
                stock_rep.write_text(json.dumps({
                    "partitions": {
                        "boot": {
                            "bytes": pkg.SIZE,
                            "header_version": 4,
                            "kernel_bytes": 4096,
                            "ramdisk_bytes": 0,
                            "os_version_field": ((16 << 14) << 11) | ((26 << 4) | 11),
                        },
                        "init_boot": {"bytes": 8 * 1024 * 1024},
                    }
                }))

                out = tmp / "dist"
                args = argparse.Namespace(input=src, ak3=ak3, output=out, avbtool=fake_avb, stock_report=stock_rep)
                pkg.package(args)

                zpath = out / "Charon-Next-Clean.zip"
                self.assertTrue(zpath.is_file())
                with zipfile.ZipFile(zpath) as z:
                    self.assertIsNone(z.testzip())
                    prov = json.loads(z.read("provenance.json").decode())
                    self.assertEqual(prov["boot_sha256"], boot_sha)
                    self.assertEqual(prov["stock_ota_gate"]["status"], "passed")
                    self.assertFalse(prov["init_boot_auto_patch"])
            finally:
                os.chdir(old_cwd)

    def test_install_script_syntax(self):
        script = pathlib.Path(pkg.__file__).with_name("charon_ak3_install.sh")
        res = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
