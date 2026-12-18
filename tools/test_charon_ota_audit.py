import contextlib
import pathlib
import struct
import tempfile
import types
import unittest

from charon_ota_audit import StrictRange, image_info, layout, official, redact_urls, validate_metadata


class _FakeResponse:
    def __init__(self, status_code=206, headers=None, chunks=None, exc=None):
        self.status_code = status_code
        self.headers = headers or {}
        self._chunks = chunks or []
        self._exc = exc

    def iter_raw(self):
        if self._exc:
            raise self._exc
        yield from self._chunks


class _FakeClient:
    def __init__(self, responses):
        self._responses = list(responses)

    @contextlib.contextmanager
    def stream(self, method, url, headers=None):
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        yield item


class AuditTest(unittest.TestCase):
    def part(self, start=0, blocks=2, src_extents=None, data_hash=b"y" * 32, data_len=32):
        op = types.SimpleNamespace(
            dst_extents=[types.SimpleNamespace(start_block=start, num_blocks=blocks)],
            src_extents=src_extents or [],
            data_length=data_len,
            data_sha256_hash=data_hash,
        )
        return types.SimpleNamespace(
            new_partition_info=types.SimpleNamespace(size=8192, hash=b"x" * 32),
            operations=[op],
        )

    def test_layout_and_delta_rejection(self):
        layout(self.part(), 4096)
        delta_op = self.part(src_extents=[types.SimpleNamespace(start_block=0, num_blocks=1)])
        bad_hash = self.part(data_hash=b"short")
        for p in (self.part(1), self.part(0, 1), self.part(0, 3), delta_op, bad_hash):
            with self.assertRaises(ValueError):
                layout(p, 4096)

    def test_source_allowlist(self):
        official("https://component-ota-cn.allawntech.com/downloadCheck")
        official("https://gauss-compotacostmanual-cn.allawnfs.com/ota.zip")
        for u in (
            "http://allawntech.com",
            "https://allawntech.com.evil.org",
            "https://user:pass@allawntech.com/ota.zip",
            "https://allawntech.com:8443/ota.zip",
            "https://localhost",
        ):
            with self.assertRaises(ValueError):
                official(u)

    def test_metadata_validation(self):
        exact = "PJZ110_17.0.1.202(CN01)"
        good = f"version_name={exact}\npost-build-incremental=PJZ110_17.0.1.202\n"
        self.assertEqual(validate_metadata(good, exact)["version_name"], exact)
        for bad in (
            good + "pre-build=old\n",
            good + "pre-build-incremental=17.0.1.100\n",
            "version_name=CPH2653_17.0.1.202(EX01)\n",
        ):
            with self.assertRaises(ValueError):
                validate_metadata(bad, exact)

    def test_strict_range_edge_cases(self):
        url = "https://gauss-compotacostmanual-cn.allawnfs.com/ota.zip?token=secret"
        ok_client = _FakeClient([
            _FakeResponse(206, {"Content-Range": "bytes 0-0/16"}, [b"P"]),
            _FakeResponse(206, {"Content-Range": "bytes 0-3/16"}, [b"PK\x03\x04"]),
        ])
        sr = StrictRange(url, client=ok_client)
        self.assertEqual(sr.size(), 16)
        self.assertEqual(sr.read_at(0, 4), b"PK\x03\x04")

        # HTTP 200 (no Range support)
        with self.assertRaises(ValueError):
            StrictRange(url, client=_FakeClient([_FakeResponse(200, {}, [b"P"])]))
        # Bad Content-Range
        with self.assertRaises(ValueError):
            StrictRange(url, client=_FakeClient([_FakeResponse(206, {"Content-Range": "bytes 1-2/16"}, [b"P"])]))
        # Size changed mid-transfer
        drift_client = _FakeClient([
            _FakeResponse(206, {"Content-Range": "bytes 0-0/16"}, [b"P"]),
            _FakeResponse(206, {"Content-Range": "bytes 1-1/32"}, [b"K"]),
        ])
        sr2 = StrictRange(url, client=drift_client)
        with self.assertRaises(ValueError):
            sr2.read_at(1, 1)
        # Truncated response
        with self.assertRaises(ValueError):
            StrictRange(url, client=_FakeClient([_FakeResponse(206, {"Content-Range": "bytes 0-0/16"}, [])]))
        # Network interruption
        with self.assertRaises(ValueError):
            StrictRange(url, client=_FakeClient([OSError("connection reset")]))

    def test_redact_urls(self):
        redacted = redact_urls("failed fetching https://cdn.allawnfs.com/file.zip?sig=secret123 now")
        self.assertNotIn("secret123", redacted)
        self.assertIn("[REDACTED_URL]", redacted)

    def test_image_info_os_patch_decode(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "boot.img"
            h = bytearray(8192)
            h[:8] = b"ANDROID!"
            # OS 16.0.0, patch level 2026-12 -> ((16<<14)<<11) | ((26<<4)|12)
            os_ver_field = ((16 << 14) << 11) | ((26 << 4) | 12)
            struct.pack_into("<4I", h, 8, 4096, 0, os_ver_field, 1584)
            struct.pack_into("<I", h, 40, 4)
            p.write_bytes(h)
            info = image_info(p)
            self.assertEqual(info["os_version"], "16.0.0")
            self.assertEqual(info["os_patch_level"], "2026-12")
