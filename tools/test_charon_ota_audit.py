import types, unittest
from charon_ota_audit import layout, official
class AuditTest(unittest.TestCase):
    def part(self,start=0,blocks=2):
        return types.SimpleNamespace(new_partition_info=types.SimpleNamespace(size=8192,hash=b"x"*32),operations=[types.SimpleNamespace(dst_extents=[types.SimpleNamespace(start_block=start,num_blocks=blocks)],data_length=32,data_sha256_hash=b"y"*32)])
    def test_layout(self):
        layout(self.part(),4096)
        for p in (self.part(1),self.part(0,1),self.part(0,3)):
            with self.assertRaises(ValueError):layout(p,4096)
    def test_source(self):
        official("https://component-ota-cn.allawntech.com/downloadCheck")
        for u in ("http://allawntech.com","https://allawntech.com.evil.org","https://localhost"):
            with self.assertRaises(ValueError):official(u)
