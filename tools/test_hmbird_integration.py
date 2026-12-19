import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PATCHES = [
    "patches/hmbird-ii/0001-fetch-hmbird.patch",
    "patches/hmbird-ii/0002-prep-common-hmbird.patch",
    "patches/hmbird-ii/0003-walt-fix-scx-guards.patch",
    "patches/hmbird-ii/0004-build-walt-hmbird-mode.patch",
    "patches/hmbird-ii/0005-build-vendor-hmbird-hook.patch",
]


class TestHmbirdIntegration(unittest.TestCase):
    def test_patches_exist_and_apply_cleanly(self):
        for rel in PATCHES:
            p = ROOT / rel
            self.assertTrue(p.is_file(), f"missing patch: {rel}")
            chk = subprocess.run(["git", "apply", "--check", str(p)], cwd=ROOT, capture_output=True, text=True)
            if chk.returncode != 0:
                rev = subprocess.run(["git", "apply", "--reverse", "--check", str(p)], cwd=ROOT, capture_output=True, text=True)
                self.assertEqual(rev.returncode, 0, f"patch neither applies nor reverses cleanly: {rel}\n{chk.stderr}")

    def test_perf_gki_conf_keeps_hardening_enabled(self):
        lines = [
            ln.strip()
            for ln in (ROOT / "perf/gki.conf").read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        for sym in ("CFI", "SHADOW_CALL_STACK", "HARDENED_USERCOPY"):
            self.assertIn(f"-e {sym}", lines, f"missing -e {sym} in perf/gki.conf")
            self.assertNotIn(f"-d {sym}", lines, f"forbidden -d {sym} in perf/gki.conf")
        self.assertIn("-e SCHED_CLASS_EXT", lines)
        self.assertIn("-e DEBUG_INFO_BTF_MODULES", lines)

    def test_hmbird_pin_and_no_closed_binary(self):
        fetch_patch = (ROOT / PATCHES[0]).read_text(encoding="utf-8")
        self.assertIn("JlANBA/op13_hmbird_II_6.18.git|32a0b0273db9384a32d97da8629c2b2e2e248566", fetch_patch)
        matches = list(ROOT.rglob("libhmbirdm.so"))
        self.assertEqual(matches, [], f"closed-source binary must not be committed: {matches}")


if __name__ == "__main__":
    unittest.main()
