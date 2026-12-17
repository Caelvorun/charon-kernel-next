import pathlib, struct, tempfile, unittest
from charon_ak3_package import inspect_boot, SIZE
class ImageTests(unittest.TestCase):
    def test_image_and_rejections(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"boot.img"
            with p.open("wb") as f:
                f.truncate(SIZE)
                f.write(b"ANDROID!"+struct.pack("<4I",4096,0,0,1584))
                f.seek(40);f.write(struct.pack("<I",4))
                f.seek(4096+56);f.write(b"ARM\x64")
                f.seek(8192);f.write(b"AVB0")
                f.seek(SIZE-64);f.write(struct.pack(">4sIIQQQ",b"AVBf",1,0,8192,8192,256))
            self.assertEqual(inspect_boot(p)["kernel_bytes"],4096)
            with p.open("r+b") as f:f.seek(40);f.write(struct.pack("<I",3))
            with self.assertRaises(ValueError):inspect_boot(p)
            with p.open("r+b") as f:f.seek(40);f.write(struct.pack("<I",4));f.seek(SIZE-64);f.write(b"BAD!")
            with self.assertRaises(ValueError):inspect_boot(p)
            with p.open("r+b") as f:f.truncate(64*1024*1024)
            with self.assertRaises(ValueError):inspect_boot(p)
