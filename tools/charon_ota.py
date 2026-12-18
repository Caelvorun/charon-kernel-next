#!/usr/bin/env python3
"""Read-only full OTA partition acquisition. No images or signed URLs in artifacts."""
import argparse, hashlib, io, json, os, pathlib, re, struct, subprocess, sys, tempfile, urllib.parse, urllib.request, zipfile
from charon_boot_gate import ARTIFACT_POLICY, decode_os_version

P = pathlib.Path
ALLOWED = {"boot", "init_boot", "vendor_boot", "dtbo", "vbmeta", "vbmeta_system", "vbmeta_vendor", "vendor_kernel_boot"}
DEVICE = {"PJZ110", "OP5D0DL1", "dodge", "sun"}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def validate_url(url):
    u = urllib.parse.urlsplit(url)
    require(u.scheme == "https" and bool(u.hostname) and not u.username and not u.password, "HTTPS OTA link required")
    return url


def resolve_ota_url(url):
    # Use the OTA client's own documented download protocol to resolve
    # the vendor's public downloadCheck endpoint before using byte ranges.
    import httpx
    from oplus_ota.protocol import DOWNLOAD_HEADERS
    validate_url(url)
    try:
        with httpx.Client(headers=DOWNLOAD_HEADERS, follow_redirects=True, timeout=45) as c:
            with c.stream("GET", url, headers={"Range": "bytes=0-0", "Accept-Encoding": "identity"}) as r:
                print("OTA endpoint status:", r.status_code, "redirects:", len(r.history), flush=True)
                require(r.status_code == 206, "OTA endpoint did not provide a valid partial response")
                require(re.fullmatch(r"bytes 0-0/[1-9][0-9]*", r.headers.get("content-range", "")), "OTA endpoint missing valid Content-Range")
                require("json" not in r.headers.get("content-type", "").lower(), "OTA server returned JSON instead of ZIP")
                final = validate_url(str(r.url))
                require(next(r.iter_bytes(chunk_size=1), b"") == b"P", "Not an OTA ZIP")
                return final
    except httpx.HTTPError:
        raise ValueError("OTA endpoint connection failed") from None


class RemoteZIP(io.RawIOBase):
    """Bounded HTTP range reader for ZIP central directory and small metadata."""
    def __init__(self, url, opener=None):
        self.url = validate_url(url)
        self._opener = opener or urllib.request.urlopen
        self.pos = 0
        self.bytes = 0
        _, self.size = self.fetch(0, 1)

    def fetch(self, start, n):
        require(0 < n <= 16 * 1024 * 1024, "Metadata range exceeds limit")
        req = urllib.request.Request(
            self.url,
            headers={"Range": f"bytes={start}-{start+n-1}", "Accept-Encoding": "identity", "User-Agent": "okhttp/3.12.12"},
        )
        try:
            with self._opener(req, timeout=60) as r:
                require(r.status == 206, "Server did not honor HTTP Range")
                m = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", r.headers.get("Content-Range", ""))
                require(m and int(m[1]) == start and int(m[2]) == start + n - 1, "Invalid Content-Range")
                total = int(m[3])
                require(not hasattr(self, "size") or total == self.size, "Remote object size changed")
                b = r.read(n + 1)
                require(len(b) == n, "Short or oversized metadata response")
                self.bytes += len(b)
                require(self.bytes <= 32 * 1024 * 1024, "Metadata budget exceeded")
                return b, total
        except ValueError:
            raise
        except OSError:
            raise ValueError("Remote metadata fetch failed or network interrupted") from None

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else (self.pos if whence == 1 else self.size) + off
        require(self.pos >= 0, "Negative seek")
        return self.pos

    def read(self, n=-1):
        n = self.size - self.pos if n < 0 else min(n, self.size - self.pos)
        if n <= 0:
            return b""
        b, _ = self.fetch(self.pos, n)
        self.pos += len(b)
        return b


def parse_metadata(s, expected=""):
    m = dict(line.split("=", 1) for line in s.splitlines() if "=" in line)
    require(m.get("ota-type") == "AB", "Expected A/B full OTA")
    require(not m.get("pre-build") and not m.get("pre-build-incremental"), "Incremental OTA requires exact old images; rejected")
    devices = set(re.split(r"[|, ]+", m.get("pre-device", "")))
    build = m.get("post-build", "")
    require(bool(devices & DEVICE) or any(x in build.split("/") for x in DEVICE), "OTA not identified as OnePlus 13")
    require(bool(build), "Missing post-build fingerprint")
    require(not expected or expected in build or expected in m.get("post-build-incremental", ""), "Requested build does not match OTA metadata")
    return {
        k: m[k]
        for k in ("ota-type", "pre-device", "post-build", "post-build-incremental", "post-sdk-level", "post-security-patch-level", "post-timestamp")
        if k in m
    }


def image_report(p):
    with p.open("rb") as f:
        h = f.read(4096)
        size = p.stat().st_size
        info = {"bytes": size}
        if h[:8] == b"ANDROID!":
            k, ram, osv, hs = struct.unpack_from("<4I", h, 8)
            v = struct.unpack_from("<I", h, 40)[0]
            require(v in (3, 4) and hs in (1580, 1584) and 4096 + k <= size, "Unexpected boot header")
            decoded = decode_os_version(osv)
            info.update(
                header_version=v,
                kernel_bytes=k,
                ramdisk_bytes=ram,
                encoded_os_version=osv,
                os_version_field=osv,
                os_version=decoded["os_version"],
                os_patch_level=decoded["os_patch_level"],
                header_bytes=hs,
            )
            if k:
                f.seek(4096)
                data = f.read(min(k, 128 * 1024 * 1024))
                banner = re.search(rb"Linux version [^\x00\n]{1,200}", data)
                if banner:
                    info["kernel_banner"] = banner.group().decode("ascii", "replace")
        elif h[:8] == b"VNDRBOOT":
            v, page, kaddr, raddr, ram = struct.unpack_from("<5I", h, 8)
            info.update(header_version=v, page_size=page, vendor_ramdisk_bytes=ram)
            if v in (3, 4) and len(h) >= 2112:
                info["dtb_bytes"] = struct.unpack_from("<I", h, 2100)[0]
        elif h[:4] == b"\xd7\xb7\xab\x1e":
            info.update(dtbo_header=list(struct.unpack_from(">8I", h)))
        elif h[:4] == b"AVB0":
            info["format"] = "vbmeta"
        else:
            info["format"] = "unknown"
        if size >= 64:
            f.seek(-64, 2)
            footer = f.read(64)
            if footer[:4] == b"AVBf":
                _, major, minor, original, offset, length = struct.unpack(">4sIIQQQ", footer[:36])
                require(original <= offset and offset + length <= size - 64, "Invalid AVB footer extent")
                info.update(avb_footer={"major": major, "minor": minor, "original_bytes": original, "vbmeta_offset": offset, "vbmeta_bytes": length})
    with p.open("rb") as f:
        info["sha256"] = hashlib.file_digest(f, "sha256").hexdigest()
    return info


def run(a):
    source = os.environ.get("OTA_SOURCE", "latest-cn")
    model = os.environ.get("OTA_MODEL", "PJZ110")
    require(model == "PJZ110", "Unsupported model")
    parts = os.environ.get("OTA_PARTITIONS", "boot,init_boot,vendor_boot,dtbo,vbmeta").split(",")
    require(parts and len(parts) == len(set(parts)) and set(parts) <= ALLOWED, "Invalid partition selection")
    if source == "latest-cn":
        r = subprocess.run(["oplus-ota", "url", "op13", "-r", "cn"], capture_output=True, text=True, timeout=120)
        require(r.returncode == 0, "OTA discovery failed")
        urls = [s.strip() for s in r.stdout.splitlines() if s.strip().startswith("https://")]
        require(len(urls) == 1, "Discovery did not return exactly one URL")
        url = urls[0]
    else:
        require(source == "explicit-url", "Unknown source")
        url = os.environ.get("OTA_URL", "")
    url = resolve_ota_url(url)
    remote = RemoteZIP(url)
    with zipfile.ZipFile(remote) as z:
        m = z.getinfo("META-INF/com/android/metadata")
        require(m.file_size <= 65536, "Unexpected OTA metadata size")
        meta = parse_metadata(z.read(m).decode(), os.environ.get("OTA_EXPECTED", ""))
        require(z.getinfo("payload.bin").compress_type == zipfile.ZIP_STORED, "Expected uncompressed payload entry")
    print("Verified metadata:", json.dumps(meta), flush=True)
    with tempfile.TemporaryDirectory(prefix="charon-ota-") as d:
        tmp = P(d)
        out = tmp / "images"
        out.mkdir()
        # Avoid exposing expiring signed URLs (including tool error logs).
        cmd = ["payload_dumper", url, "-U", "okhttp/3.12.12", "-i", ",".join(parts), "-o", str(out), "-t", "4"]
        r = subprocess.run(cmd, capture_output=True, timeout=1000)
        require(r.returncode == 0, "Partition extraction failed; URL or operation support may need review")
        report = {
            "status": "ok",
            "source": source,
            "model": model,
            "metadata": meta,
            "ota_bytes": remote.size,
            "metadata_range_bytes": remote.bytes,
            "artifact_policy": ARTIFACT_POLICY,
            "extractor": "payload-dumper-rust 0.8.4 (verification enabled)",
            "partitions": {},
        }
        a.report.mkdir(exist_ok=False)
        for n in parts:
            p = out / (n + ".img")
            require(p.is_file() and not p.is_symlink() and p.stat().st_size > 0, "Missing extracted partition: " + n)
            result = image_report(p)
            if n in ("boot", "init_boot"):
                require("header_version" in result, "Invalid boot-chain image")
            avb = subprocess.run([sys.executable, str(a.avbtool), "info_image", "--image", str(p)], capture_output=True, text=True, timeout=60)
            result["avb_info_available"] = avb.returncode == 0
            if avb.returncode == 0:
                (a.report / (n + ".avb.txt")).write_text(avb.stdout)
            report["partitions"][n] = result
        (a.report / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        print("OTA_ANALYSIS_OK", json.dumps(report), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--avbtool", type=P, required=True)
    p.add_argument("--report", type=P, required=True)
    args = p.parse_args()
    try:
        run(args)
    except Exception as e:
        report_file = args.report / "report.json"
        if report_file.exists():
            report_file.unlink()
        # Never print exceptions containing signed URLs or subprocess arguments.
        print("OTA_ANALYSIS_FAILED:", str(e) if isinstance(e, ValueError) and not isinstance(e, UnicodeError) else type(e).__name__, file=sys.stderr)
        sys.exit(1)
