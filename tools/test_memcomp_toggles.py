import os
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools/charon_memcomp_config.sh"


class TestMemcompToggles(unittest.TestCase):
    def _run(self, env_extra=None, conf_path=None):
        env = os.environ.copy()
        for k in ("CHARON_MEMCOMP_LZ4KD", "CHARON_MEMCOMP_SDDC", "CHARON_MEMCOMP_ZMS", "CHARON_MEMCOMP_DEFAULT"):
            env.pop(k, None)
        if env_extra:
            env.update(env_extra)
        cmd = ["bash", str(SCRIPT)]
        if conf_path:
            cmd.append(str(conf_path))
        return subprocess.run(cmd, env=env, capture_output=True, text=True)

    def test_bash_syntax(self):
        res = subprocess.run(["bash", "-n", str(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_defaults_keep_lz4_and_all_experimental_off(self):
        res = self._run()
        self.assertEqual(res.returncode, 0, res.stderr)
        out = res.stdout
        self.assertIn("CHARON_MEMCOMP_DEFAULT=lz4", out)
        self.assertIn("CONFIG_ZRAM_DEF_COMP=lz4", out)
        self.assertIn("# CONFIG_CHARON_MEMCOMP_LZ4KD is not set", out)
        self.assertIn("# CONFIG_CHARON_MEMCOMP_SDDC is not set", out)
        self.assertIn("# CONFIG_CHARON_MEMCOMP_ZMS is not set", out)

    def test_independent_toggles_preserve_default_lz4(self):
        for flag, expected in (
            ("CHARON_MEMCOMP_LZ4KD", "CONFIG_CHARON_MEMCOMP_LZ4KD=m"),
            ("CHARON_MEMCOMP_SDDC", "CONFIG_CHARON_MEMCOMP_SDDC=y"),
            ("CHARON_MEMCOMP_ZMS", "CONFIG_CHARON_MEMCOMP_ZMS=y"),
        ):
            res = self._run({flag: "1"})
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("CONFIG_ZRAM_DEF_COMP=lz4", res.stdout)
            self.assertIn(expected, res.stdout)
            for other in ("CONFIG_CHARON_MEMCOMP_LZ4KD", "CONFIG_CHARON_MEMCOMP_SDDC", "CONFIG_CHARON_MEMCOMP_ZMS"):
                if not expected.startswith(other):
                    self.assertIn(f"# {other} is not set", res.stdout)

    def test_rejects_changing_default_away_from_lz4(self):
        res = self._run({"CHARON_MEMCOMP_DEFAULT": "lz4kd"})
        self.assertNotEqual(res.returncode, 0)

    def test_rejects_disabled_hardening(self):
        with tempfile.NamedTemporaryFile("w", delete=False) as tf:
            tf.write("-d CFI\n")
            path = pathlib.Path(tf.name)
        try:
            res = self._run(conf_path=path)
            self.assertNotEqual(res.returncode, 0)
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
