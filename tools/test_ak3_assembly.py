import hashlib, io, json, pathlib, subprocess, sys, tempfile, unittest, zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _sha(b):
    return hashlib.sha256(b).hexdigest()


class AssemblyTest(unittest.TestCase):
    def _make_fixtures(self, td):
        ak3 = td / "ak3"
        (ak3 / "tools").mkdir(parents=True)
        (ak3 / "META-INF/com/google/android").mkdir(parents=True)
        (ak3 / "LICENSE").write_bytes(b"GPL")
        for n in ("update-binary", "updater-script"):
            (ak3 / "META-INF/com/google/android" / n).write_bytes(b"x")
        for t in ("ak3-core.sh", "busybox", "fec", "httools_static",
                  "lptools_static", "magiskboot", "magiskpolicy",
                  "snapshotupdater_static"):
            (ak3 / "tools" / t).write_bytes(b"x")
        blobs = {}
        for n in ("Image", "kernelsu.ko", "ksud", "footer", "lib.so",
                  "tuner", "susfs_guard"):
            blobs[n] = td / n
            blobs[n].write_bytes(b"dummy-" + n.encode())
        return ak3, blobs

    def _base_cmd(self, ak3, blobs, out):
        return [
            sys.executable, str(ROOT / "tools/ak3_assembly.py"),
            "--image", str(blobs["Image"]),
            "--kernelsu-ko", str(blobs["kernelsu.ko"]),
            "--ksud", str(blobs["ksud"]),
            "--avb-footer", str(blobs["footer"]),
            "--libhmbirdm", str(blobs["lib.so"]),
            "--tuner", str(blobs["tuner"]),
            "--ak3", str(ak3),
            "--kernel-string", "test",
            "--output", str(out),
        ]

    def test_structure_matches_reference(self):
        with tempfile.TemporaryDirectory() as td:
            ak3, blobs = self._make_fixtures(pathlib.Path(td))
            out = pathlib.Path(td) / "out.zip"
            r = subprocess.run(self._base_cmd(ak3, blobs, out),
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            ref = json.loads((ROOT / "packaging/reference/"
                              "reference-manifest.json").read_text())
            with zipfile.ZipFile(out) as z:
                self.assertEqual(set(z.namelist()), set(ref["files"]))
                script = z.read("anykernel.sh").decode()
                self.assertIn("kernel.string=test", script)
                self.assertIn("ak3_avb_footer", script)
                self.assertIn("boot-patch", script)
                tuning = zipfile.ZipFile(io.BytesIO(
                    z.read("k618_tuning.zip")))
                self.assertIn("module.prop", tuning.namelist())
                self.assertIn(b"k618_kernel_tuning",
                              tuning.read("module.prop"))

    def test_ksu_next_kg6_strict_with_valid_pins(self):
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            ak3, blobs = self._make_fixtures(td)
            out = td / "kg6.zip"
            cmd = self._base_cmd(ak3, blobs, out) + [
                "--root-profile", "ksu-next-kg6",
                "--kernelsu-ko-sha256", _sha(blobs["kernelsu.ko"].read_bytes()),
                "--ksud-sha256", _sha(blobs["ksud"].read_bytes()),
                "--strict",
            ]
            r = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            report = json.loads(r.stdout)
            self.assertEqual(report["root_profile"], "ksu-next-kg6")
            self.assertFalse(report["susfs_autoload"])
            self.assertTrue(report["dev_artifact_unverified"])
            self.assertEqual(report["pin_status"]["kernelsu.ko"], "matched")
            self.assertEqual(report["pin_status"]["tools/ksud"], "matched")
            with zipfile.ZipFile(out) as z:
                script = z.read("anykernel.sh").decode()
                self.assertIn("KernelSU-Next dev kg6", script)
                self.assertIn("SUSFS_AUTOLOAD=0;", script)

    def test_ksu_next_kg6_strict_fails_without_pins(self):
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            ak3, blobs = self._make_fixtures(td)
            out = td / "kg6-unpinned.zip"
            cmd = self._base_cmd(ak3, blobs, out) + [
                "--root-profile", "ksu-next-kg6", "--strict",
            ]
            r = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("missing pin", r.stderr)

    def test_ksu_next_kg6_strict_fails_on_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            ak3, blobs = self._make_fixtures(td)
            out = td / "kg6-bad.zip"
            cmd = self._base_cmd(ak3, blobs, out) + [
                "--root-profile", "ksu-next-kg6",
                "--kernelsu-ko-sha256", "0" * 64,
                "--ksud-sha256", _sha(blobs["ksud"].read_bytes()),
                "--strict",
            ]
            r = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("hash mismatch", r.stderr)

    def test_ksu_next_kg6_susfs_autoload_and_guard(self):
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            ak3, blobs = self._make_fixtures(td)
            out = td / "kg6-susfs.zip"
            cmd = self._base_cmd(ak3, blobs, out) + [
                "--root-profile", "ksu-next-kg6",
                "--susfs-autoload",
                "--susfs-guard", str(blobs["susfs_guard"]),
                "--kernelsu-ko-sha256", _sha(blobs["kernelsu.ko"].read_bytes()),
                "--ksud-sha256", _sha(blobs["ksud"].read_bytes()),
                "--susfs-guard-sha256", _sha(blobs["susfs_guard"].read_bytes()),
                "--strict",
            ]
            r = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            report = json.loads(r.stdout)
            self.assertTrue(report["susfs_autoload"])
            self.assertEqual(report["pin_status"]["susfs_guard"], "matched")
            with zipfile.ZipFile(out) as z:
                self.assertIn("susfs_guard", z.namelist())
                script = z.read("anykernel.sh").decode()
                self.assertIn("SUSFS_AUTOLOAD=1;", script)
                self.assertIn("post-fs-data.d/99-charon-susfs-guard.sh", script)

    def test_official_rejects_susfs_autoload(self):
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            ak3, blobs = self._make_fixtures(td)
            out = td / "official-susfs.zip"
            cmd = self._base_cmd(ak3, blobs, out) + ["--susfs-autoload"]
            r = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("only supported with", r.stderr)


if __name__ == "__main__":
    unittest.main()
