#!/usr/bin/env python3
"""Assemble a reference-shaped AK3 zip from externally supplied components.

Closed-source / dev binaries (Image, kernelsu.ko, ksud, ak3_avb_footer,
libhmbirdm.so, k618_tuner, susfs_guard) are never committed; they are supplied
at assembly time and verified against manifest / CLI SHA-256 pins when
--strict is used.

Supported root profiles:
  - official (default): official KernelSU LKM, verified against
    packaging/reference/reference-manifest.json.
  - ksu-next-kg6 (optional): KernelSU-Next dev kg6 LKM + ksud with mandatory
    SHA-256 pinning under --strict and optional SUSFS guard post-fs-data
    autoload (--susfs-autoload). Not physically verified on device.

See docs/AK3-ASSEMBLY.md and docs/AK3-KSU-NEXT-KG6.md.
"""
import argparse, hashlib, io, json, pathlib, re, zipfile

P = pathlib.Path
ROOT = P(__file__).resolve().parent.parent
AK3_TOOLS = ["ak3-core.sh", "busybox", "fec", "httools_static",
             "lptools_static", "magiskboot", "magiskpolicy",
             "snapshotupdater_static"]
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def is_valid_sha256(val):
    return isinstance(val, str) and bool(HEX64.match(val.lower()))


def add(z, arc, data, mode=0o644):
    info = zipfile.ZipInfo(arc, date_time=(2026, 1, 1, 0, 0, 0))
    info.external_attr = mode << 16
    info.compress_type = zipfile.ZIP_DEFLATED
    z.writestr(info, data)


def build_tuning(addon_dir, libhmbirdm, tuner):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        add(z, "META-INF/com/google/android/update-binary",
            b"#!/sbin/sh\n# KernelSU module installer placeholder\n", 0o755)
        add(z, "META-INF/com/google/android/updater-script", b"#MAGISK\n")
        add(z, "system/system_ext/lib64/libhmbirdm.so",
            P(libhmbirdm).read_bytes())
        xml = (addon_dir / "sys_hummingbird_scene_config.xml").read_bytes()
        add(z, "system/system_ext/etc/sys_hummingbird_scene_config.xml", xml)
        add(z, "my_product/etc/extension/sys_hummingbird_scene_config.xml", xml)
        for name in ("sepolicy.rule", "module.prop"):
            add(z, name, (addon_dir / name).read_bytes())
        add(z, "service.sh", (addon_dir / "service.sh").read_bytes(), 0o755)
        add(z, "customize.sh", (addon_dir / "customize.sh").read_bytes(), 0o755)
        add(z, "bin/k618_tuner", P(tuner).read_bytes(), 0o755)
    return buf.getvalue()


def assemble(a):
    root_profile = getattr(a, "root_profile", "official")
    susfs_autoload = bool(getattr(a, "susfs_autoload", False))
    susfs_guard = getattr(a, "susfs_guard", None)

    if root_profile == "official" and (susfs_autoload or susfs_guard):
        raise SystemExit(
            "--susfs-autoload / --susfs-guard are only supported with "
            "--root-profile ksu-next-kg6")

    ref = json.loads((ROOT / "packaging/reference/reference-manifest.json")
                     .read_text())

    if root_profile == "ksu-next-kg6":
        tmpl = (ROOT / "packaging/anykernel-ksu-next-kg6.sh.tmpl").read_text()
        script = (tmpl.replace("@KERNEL_STRING@", a.kernel_string)
                  .replace("@SUSFS_AUTOLOAD@", "1" if susfs_autoload else "0"))
        assert "@SUSFS_AUTOLOAD@" not in script
    else:
        tmpl = (ROOT / "packaging/anykernel.sh.tmpl").read_text()
        script = tmpl.replace("@KERNEL_STRING@", a.kernel_string)
    assert "@KERNEL_STRING@" not in script

    parts = {
        "anykernel.sh": (script.encode(), 0o755),
        "Image": (P(a.image).read_bytes(), 0o644),
        "kernelsu.ko": (P(a.kernelsu_ko).read_bytes(), 0o644),
        "tools/ksud": (P(a.ksud).read_bytes(), 0o755),
        "tools/ak3_avb_footer": (P(a.avb_footer).read_bytes(), 0o755),
        "k618_tuning.zip": (build_tuning(
            ROOT / "packaging/k618-tuning", a.libhmbirdm, a.tuner), 0o644),
    }
    if susfs_guard:
        parts["susfs_guard"] = (P(susfs_guard).read_bytes(), 0o644)

    ak3 = P(a.ak3)
    parts["LICENSE"] = ((ak3 / "LICENSE").read_bytes(), 0o644)
    for sub in ("META-INF/com/google/android/update-binary",
                "META-INF/com/google/android/updater-script"):
        parts[sub] = ((ak3 / sub).read_bytes(), 0o755)
    for t in AK3_TOOLS:
        parts[f"tools/{t}"] = ((ak3 / "tools" / t).read_bytes(), 0o755)

    diffs = []
    pin_status = {}
    component_sha256 = {
        k: sha_bytes(parts[k][0])
        for k in ("kernelsu.ko", "tools/ksud", "susfs_guard")
        if k in parts
    }

    if root_profile == "official":
        for name, meta in ref["files"].items():
            if name not in parts:
                diffs.append(f"missing: {name}")
            elif sha_bytes(parts[name][0]) != meta["sha256"]:
                diffs.append(f"differs: {name}")
        for name in parts:
            if name not in ref["files"]:
                diffs.append(f"extra: {name}")
        if a.strict and diffs:
            raise SystemExit("strict reference mismatch:\n" + "\n".join(diffs))
    else:
        pin_path = (P(a.pin_manifest) if a.pin_manifest
                    else ROOT / "packaging/profiles/ksu-next-kg6.json")
        profile_meta = json.loads(pin_path.read_text())
        cli_pins = {
            "kernelsu.ko": a.kernelsu_ko_sha256,
            "tools/ksud": a.ksud_sha256,
            "susfs_guard": a.susfs_guard_sha256,
        }
        pin_errors = []
        for name in ("kernelsu.ko", "tools/ksud", "susfs_guard"):
            if name == "susfs_guard" and name not in parts:
                continue
            expected = cli_pins.get(name)
            if not expected:
                expected = (profile_meta.get("files", {})
                            .get(name, {}).get("sha256"))
            actual = component_sha256[name]
            if not expected:
                pin_status[name] = "unpinned"
                pin_errors.append(f"missing pin: {name} (actual={actual})")
            elif not is_valid_sha256(expected):
                pin_status[name] = "invalid-pin"
                pin_errors.append(f"invalid sha256 pin for {name}: {expected}")
            elif actual != expected.lower():
                pin_status[name] = "mismatch"
                pin_errors.append(
                    f"hash mismatch: {name} expected={expected.lower()} "
                    f"actual={actual}")
            else:
                pin_status[name] = "matched"
        diffs.extend(pin_errors)
        if a.strict and pin_errors:
            raise SystemExit(
                "strict ksu-next-kg6 pin failure:\n" + "\n".join(pin_errors))

    out = P(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(parts):
            add(z, name, parts[name][0], parts[name][1])

    report = {
        "output": str(out),
        "root_profile": root_profile,
        "susfs_autoload": susfs_autoload,
        "dev_artifact_unverified": root_profile == "ksu-next-kg6",
        "files": sorted(parts),
        "component_sha256": component_sha256,
        "pin_status": pin_status,
        "reference_diffs": diffs,
    }
    print(json.dumps(report, indent=2))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--image", required=True)
    p.add_argument("--kernelsu-ko", required=True)
    p.add_argument("--ksud", required=True)
    p.add_argument("--avb-footer", required=True)
    p.add_argument("--libhmbirdm", required=True)
    p.add_argument("--tuner", required=True)
    p.add_argument("--ak3", required=True, help="AnyKernel3 upstream checkout")
    p.add_argument("--kernel-string", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--root-profile", choices=("official", "ksu-next-kg6"),
                   default="official",
                   help="Root LKM profile (default: official)")
    p.add_argument("--susfs-autoload", action="store_true",
                   help="Enable SUSFS guard post-fs-data autoload (ksu-next-kg6 only)")
    p.add_argument("--susfs-guard",
                   help="Optional susfs_guard binary (ksu-next-kg6 only)")
    p.add_argument("--pin-manifest",
                   help="Optional JSON manifest with pinned SHA-256 digests")
    p.add_argument("--kernelsu-ko-sha256",
                   help="Expected SHA-256 digest for kernelsu.ko")
    p.add_argument("--ksud-sha256",
                   help="Expected SHA-256 digest for tools/ksud")
    p.add_argument("--susfs-guard-sha256",
                   help="Expected SHA-256 digest for susfs_guard")
    p.add_argument("--strict", action="store_true",
                   help="fail unless every file matches reference/profile hash pins")
    assemble(p.parse_args())


if __name__ == "__main__":
    main()
