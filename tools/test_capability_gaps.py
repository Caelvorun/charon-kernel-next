import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools/charon_capability_gaps.sh"


class TestCapabilityGaps(unittest.TestCase):
    def test_bash_syntax(self):
        res = subprocess.run(["bash", "-n", str(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_preserves_security_and_key_capabilities(self):
        text = SCRIPT.read_text(encoding="utf-8")
        for sym in ("CFI", "MODULE_SIG", "SECURITY_SELINUX", "NOMOUNT", "TMPFS_XATTR", "TMPFS_POSIX_ACL", "SCHED_CLASS_EXT"):
            self.assertIn(sym, text)
        self.assertIn("-d DEVTMPFS_MOUNT", text)
        self.assertNotIn("-d CFI", text)
        self.assertNotIn("-d SHADOW_CALL_STACK", text)
        self.assertNotIn("-d HARDENED_USERCOPY", text)


if __name__ == "__main__":
    unittest.main()
