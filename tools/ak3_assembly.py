#!/usr/bin/env python3
"""Assemble a reference-shaped AK3 zip from externally supplied components.

Closed-source binaries (Image, kernelsu.ko, ksud, ak3_avb_footer,
libhmbirdm.so, k618_tuner) are never committed; they are supplied at
assembly time and verified against packaging/reference manifest hashes
when --strict is used. See docs/AK3-ASSEMBLY.md.
"""
import argparse, hashlib, io, json, pathlib, zipfile

P = pathlib.Path
ROOT = P(__file__).resolve().parent.parent
AK3_TOOLS = ["ak3-core.sh", "busybox", "fec", "httools_static",
             "lptools_static", "magiskboot", "magiskpolicy",
             "snapshotupdater_static"]


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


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
    ref = json.loads((ROOT / "packaging/reference/reference-manifest.json")
                     .read_text())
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
    ak3 = P(a.ak3)
    parts["LICENSE"] = ((ak3 / "LICENSE").read_bytes(), 0o644)
    for sub in ("META-INF/com/google/android/update-binary",
                "META-INF/com/google/android/updater-script"):
        parts[sub] = ((ak3 / sub).read_bytes(), 0o755)
    for t in AK3_TOOLS:
        parts[f"tools/{t}"] = ((ak3 / "tools" / t).read_bytes(), 0o755)

    diffs = []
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

    out = P(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(parts):
            add(z, name, parts[name][0], parts[name][1])
    print(json.dumps({"output": str(out), "files": sorted(parts),
                      "reference_diffs": diffs}, indent=2))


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
    p.add_argument("--strict", action="store_true",
                   help="fail unless every file matches the reference hash")
    assemble(p.parse_args())


if __name__ == "__main__":
    main()
