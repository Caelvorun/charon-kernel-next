#!/usr/bin/env python3
"""Verify build.yml integrates the three staged upstream patches cleanly."""
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
BUILD_YML = ROOT / ".github" / "workflows" / "build.yml"
PATCHES = [
    ROOT / "patches" / "upstream-test95" / "a8859c89-charger-adsp-usb-type.patch",
    ROOT / "patches" / "upstream-walunt236" / "209073ea-mm-osvelte-rust-ashmem.patch",
    ROOT / "patches" / "upstream-walunt236" / "3d621493-qcacld-op13-618.patch",
]


class TestBuildPatchIntegration(unittest.TestCase):
    def test_build_yml_wires_all_three_patches(self):
        yml = BUILD_YML.read_text(encoding="utf-8")
        for p in PATCHES:
            rel = p.relative_to(ROOT).as_posix()
            self.assertIn(rel, yml, f"Missing patch in build.yml: {rel}")
        self.assertIn("git apply --reverse --check", yml)
        # Ensure patches are applied before recipe hash calculation & build_vendor.sh
        self.assertLess(
            yml.index("Apply staged upstream fixes"),
            yml.index("Record toolchain identity"),
        )
        self.assertLess(
            yml.index("Apply staged upstream fixes"),
            yml.index("bash scripts/build_vendor.sh"),
        )

    def test_all_three_patches_apply_together_cleanly(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            (tmp / "scripts").mkdir(parents=True)
            for name in ("build_vendor.sh", "oplus_fix.py", "vendor_fix618.py"):
                shutil.copy2(ROOT / "scripts" / name, tmp / "scripts" / name)
            for p in PATCHES:
                chk = subprocess.run(
                    ["git", "apply", "--check", str(p)],
                    cwd=tmp, capture_output=True, text=True,
                )
                self.assertEqual(chk.returncode, 0, f"{p.name}: {chk.stderr}")
                subprocess.check_call(["git", "apply", str(p)], cwd=tmp)
                rev = subprocess.run(
                    ["git", "apply", "--reverse", "--check", str(p)],
                    cwd=tmp, capture_output=True, text=True,
                )
                self.assertEqual(rev.returncode, 0, f"reverse failed for {p.name}: {rev.stderr}")


if __name__ == "__main__":
    unittest.main()
