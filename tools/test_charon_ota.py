import pathlib, tempfile, struct, unittest
from charon_ota import parse_metadata,image_report
class Tests(unittest.TestCase):
    def test_full(self):
        m="ota-type=AB\npre-device=OP5D0DL1\npost-build=OnePlus/PJZ110/OP5D0DL1:17/test\npost-build-incremental=202\n"
        self.assertEqual(parse_metadata(m,"202")["post-build-incremental"],"202")
        for bad,expected in [(m+"pre-build=old\n",""),(m,"300"),(m.replace("OP5D0DL1","other").replace("PJZ110","other"),"")]:
            with self.assertRaises(ValueError):parse_metadata(bad,expected)
    def test_boot(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"boot.img";h=bytearray(8192);h[:8]=b"ANDROID!"
            struct.pack_into("<4I",h,8,4096,0,0,1584);struct.pack_into("<I",h,40,4)
            p.write_bytes(h)
            self.assertEqual(image_report(p)["kernel_bytes"],4096)
            struct.pack_into("<I",h,40,2);p.write_bytes(h)
            with self.assertRaises(ValueError):image_report(p)
