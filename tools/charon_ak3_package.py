#!/usr/bin/env python3
"""Build a sealed boot-only AK3 from one verified full-build artifact."""
import argparse, hashlib, json, os, pathlib, re, shutil, struct, subprocess, sys, zipfile
from charon_boot_gate import DEFAULT_BOOT_PARTITION_BYTES, compare_boot_against_stock, inspect_boot_image

P = pathlib.Path
SIZE = DEFAULT_BOOT_PARTITION_BYTES
BUILD_NAME = "Charon Next 6.18.68 AK3 capability gap build"
BRANCH = "integration/ak3-61868-capability-gaps"
WORKFLOW = ".github/workflows/charon-capability-gaps.yml"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def gh(path):
    return json.loads(subprocess.check_output(["gh", "api", path], text=True))


def select():
    repo, run = os.environ["GITHUB_REPOSITORY"], os.environ["BUILD_RUN"]
    require(re.fullmatch(r"[1-9][0-9]*", run), "Invalid run ID")
    r = gh(f"repos/{repo}/actions/runs/{run}")
    require(r["status"] == "completed" and r["conclusion"] == "success", "Build not successful")
    require(r["name"] == BUILD_NAME and r["path"].split("@")[0] == WORKFLOW and r["head_branch"] == BRANCH, "Wrong build workflow/branch")
    require(r["head_repository"]["id"] == r["repository"]["id"], "External fork run")
    require(r["event"] in ("push", "workflow_dispatch"), "Unexpected build event")
    a = gh(f"repos/{repo}/actions/runs/{run}/artifacts?per_page=100")
    matches = [x for x in a["artifacts"] if re.fullmatch(r"charon-61868-capability-gaps-[0-9]+", x["name"]) and not x["expired"]]
    require(len(matches) == 1, "Expected one full build artifact")
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write("artifact=" + matches[0]["name"] + "\n")
    P("source.json").write_text(json.dumps({"repository": repo, "run": int(run), "commit": r["head_sha"], "artifact_id": matches[0]["id"]}, indent=2) + "\n")


def inspect_boot(p):
    return inspect_boot_image(p, expected_partition_bytes=SIZE)


def package(a):
    src, ak3, out = a.input, a.ak3, a.output
    boot = src / "boot-full.img"
    ko = src / "android17-6.18_kernelsu.ko"
    release = (src / "gki/kernel.release").read_text().strip()
    require(re.fullmatch(r"6\.18\.68-android17-[A-Za-z0-9._-]+", release), "Unexpected kernel release")
    expected = (src / "boot-full.img.sha256").read_text().split()[0]
    require(re.fullmatch("[0-9a-f]{64}", expected) and sha(boot) == expected, "Boot source checksum mismatch")
    details = inspect_boot(boot)
    stock_gate = None
    if getattr(a, "stock_report", None):
        stock_data = json.loads(a.stock_report.read_text())
        stock_gate = compare_boot_against_stock(details, stock_data)
    with ko.open("rb") as f:
        hdr = f.read(64)
    require(hdr[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<H", hdr, 18)[0] == 183, "Not AArch64 ELF LKM")
    require(b"vermagic=" + release.encode() + b" " in ko.read_bytes(), "LKM vermagic mismatch")
    out.mkdir(exist_ok=False)
    # Isolated filename for AVB descriptor resolution: never accidentally verify diagnostic boot.img.
    image = out / "boot.img"
    shutil.copyfile(boot, image)
    subprocess.run([sys.executable, str(a.avbtool), "verify_image", "--image", str(image)], check=True)
    manifest = json.loads(P("source.json").read_text())
    manifest.update(
        details,
        kernel_release=release,
        boot_sha256=expected,
        lkm_sha256=sha(ko),
        ak3_commit="41f04bdb4ee30a44e429c2c1131d5e8bb32b15f1",
        experimental=True,
        init_boot_auto_patch=False,
    )
    if stock_gate is not None:
        manifest["stock_ota_gate"] = stock_gate
    script = P(__file__).with_name("charon_ak3_install.sh")
    subprocess.run(["bash", "-n", str(script)], check=True)
    target = out / "Charon-Next-Clean.zip"
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for sub in ("META-INF", "tools"):
            for f in sorted((ak3 / sub).rglob("*")):
                require(not f.is_symlink(), "Unexpected AK3 symlink")
                if f.is_file():
                    z.write(f, f.relative_to(ak3))
        z.write(ak3 / "LICENSE", "LICENSE")
        z.write(script, "anykernel.sh")
        z.write(image, "boot-full.img")
        z.writestr("boot.sha256", expected + "\n")
        z.writestr("provenance.json", json.dumps(manifest, indent=2) + "\n")
    with zipfile.ZipFile(target) as z:
        require(z.testzip() is None, "ZIP CRC failed")
        require({"META-INF/com/google/android/update-binary", "anykernel.sh", "boot-full.img", "boot.sha256"} <= set(z.namelist()), "Incomplete AK3")
        with z.open("boot-full.img") as f:
            require(hashlib.file_digest(f, "sha256").hexdigest() == expected, "ZIP boot payload mismatch")
    shutil.copyfile(ko, out / "android17-6.18_kernelsu.ko")
    (out / "provenance.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (out / "INSTALL.txt").write_text(
        "EXPERIMENTAL: no physical device validation. Back up stock boot AND init_boot off-device. "
        "Confirm OnePlus 13 and 96 MiB boot. Test with fastboot boot boot.img first. "
        "Clean ZIP writes exact signed boot to active slot only; Android Kernel Flasher, not recovery. "
        "init_boot is untouched. For KernelSU LKM root, separately prepare the matching init_boot with the "
        "official manager and the supplied ko before reboot; never assume an old 6.6 LKM is compatible. "
        "Do not flash the outer Actions artifact ZIP. AVB uses upstream test signing; unlocked bootloader only. "
        "No automatic reboot.\n"
    )
    (out / "SHA256SUMS").write_text("".join(f"{sha(p)}  {p.name}\n" for p in sorted(out.iterdir()) if p.is_file()))
    print(json.dumps(manifest, indent=2))


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("select")
    a = sub.add_parser("package")
    for n in ("input", "ak3", "output", "avbtool"):
        a.add_argument("--" + n, type=P, required=True)
    a.add_argument("--stock-report", type=P, required=False)
    args = p.parse_args()
    if args.cmd == "select":
        select()
    else:
        package(args)


if __name__ == "__main__":
    main()
