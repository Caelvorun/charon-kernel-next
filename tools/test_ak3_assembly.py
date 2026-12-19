import json, pathlib, subprocess, sys, tempfile, unittest, zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent


class AssemblyTest(unittest.TestCase):
    def test_structure_matches_reference(self):
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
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
                      "tuner"):
                blobs[n] = td / n
                blobs[n].write_bytes(b"dummy-" + n.encode())
            out = td / "out.zip"
            r = subprocess.run(
                [sys.executable, str(ROOT / "tools/ak3_assembly.py"),
                 "--image", blobs["Image"], "--kernelsu-ko", blobs["kernelsu.ko"],
                 "--ksud", blobs["ksud"], "--avb-footer", blobs["footer"],
                 "--libhmbirdm", blobs["lib.so"], "--tuner", blobs["tuner"],
                 "--ak3", ak3, "--kernel-string", "test", "--output", out],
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
                tuning = zipfile.ZipFile(__import__("io").BytesIO(
                    z.read("k618_tuning.zip")))
                self.assertIn("module.prop", tuning.namelist())
                self.assertIn(b"k618_kernel_tuning",
                              tuning.read("module.prop"))


if __name__ == "__main__":
    unittest.main()
