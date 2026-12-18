import pathlib
import struct
import tempfile
import unittest

from charon_ota import RemoteZIP, image_report, parse_metadata, validate_url


class _FakeHTTPResp:
    def __init__(self, status=206, headers=None, body=b""):
        self.status = status
        self.headers = headers or {}
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, n=-1):
        return self._body if n < 0 else self._body[:n]


class Tests(unittest.TestCase):
    def test_full_and_rejections(self):
        m = "ota-type=AB\npre-device=OP5D0DL1\npost-build=OnePlus/PJZ110/OP5D0DL1:17/test\npost-build-incremental=202\n"
        self.assertEqual(parse_metadata(m, "202")["post-build-incremental"], "202")
        for bad, expected in [
            (m + "pre-build=old\n", ""),
            (m + "pre-build-incremental=100\n", ""),
            (m.replace("ota-type=AB", "ota-type=BLOCK"), ""),
            (m, "300"),
            (m.replace("OP5D0DL1", "other").replace("PJZ110", "other"), ""),
        ]:
            with self.assertRaises(ValueError):
                parse_metadata(bad, expected)

    def test_validate_url(self):
        validate_url("https://example.allawnfs.com/ota.zip")
        for bad in ("http://example.allawnfs.com/ota.zip", "https://user:pw@example.com/ota.zip", "https:///nohost"):
            with self.assertRaises(ValueError):
                validate_url(bad)

    def test_remote_zip_range_and_network_errors(self):
        url = "https://example.allawnfs.com/ota.zip"
        responses = [
            _FakeHTTPResp(206, {"Content-Range": "bytes 0-0/10"}, b"P"),
            _FakeHTTPResp(206, {"Content-Range": "bytes 0-3/10"}, b"PK\x03\x04"),
        ]
        rz = RemoteZIP(url, opener=lambda req, timeout=60: responses.pop(0))
        self.assertEqual(rz.size, 10)
        self.assertEqual(rz.read(4), b"PK\x03\x04")

        # HTTP 200 (no Range support)
        with self.assertRaises(ValueError):
            RemoteZIP(url, opener=lambda req, timeout=60: _FakeHTTPResp(200, {}, b"P"))
        # Invalid Content-Range
        with self.assertRaises(ValueError):
            RemoteZIP(url, opener=lambda req, timeout=60: _FakeHTTPResp(206, {"Content-Range": "bytes 2-2/10"}, b"P"))
        # Short read
        with self.assertRaises(ValueError):
            RemoteZIP(url, opener=lambda req, timeout=60: _FakeHTTPResp(206, {"Content-Range": "bytes 0-0/10"}, b""))
        # Network interruption
        def _boom(req, timeout=60):
            raise OSError("network dropped")
        with self.assertRaises(ValueError):
            RemoteZIP(url, opener=_boom)

    def test_boot_and_avb_footer(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "boot.img"
            h = bytearray(8192)
            h[:8] = b"ANDROID!"
            os_ver_field = ((16 << 14) << 11) | ((26 << 4) | 11)
            struct.pack_into("<4I", h, 8, 4096, 0, os_ver_field, 1584)
            struct.pack_into("<I", h, 40, 4)
            p.write_bytes(h)
            rep = image_report(p)
            self.assertEqual(rep["kernel_bytes"], 4096)
            self.assertEqual(rep["os_patch_level"], "2026-11")
            struct.pack_into("<I", h, 40, 2)
            p.write_bytes(h)
            with self.assertRaises(ValueError):
                image_report(p)
