#!/usr/bin/env python3
"""Shared GKI boot-chain capacity, AVB footer, and stock-OTA comparison gates."""
from __future__ import annotations

import argparse
import json
import pathlib
import struct
from typing import Any

PAGE_SIZE = 4096
DEFAULT_BOOT_PARTITION_BYTES = 100_663_296  # 96 MiB (OnePlus 13 / SM8750)
LEGACY_BOOT_PARTITION_BYTES = 64 * 1024 * 1024  # 64 MiB
AVB_FOOTER_BYTES = 64

ARTIFACT_POLICY = {
    "report_only": True,
    "contains_images": False,
    "images_retained": False,
    "note": (
        "Artifact contains metadata, hashes, and read-only AVB reports only. "
        "Stock partition images are deleted with the ephemeral runner and are NOT backed up."
    ),
}


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def page_align(size: int, page_size: int = PAGE_SIZE) -> int:
    return ((size + page_size - 1) // page_size) * page_size


def decode_os_version(os_version_field: int) -> dict[str, str | None]:
    if not os_version_field:
        return {"os_version": None, "os_patch_level": None}
    os_ver_bits = (os_version_field >> 11) & 0x1FFFFF
    patch_bits = os_version_field & 0x7FF
    major = (os_ver_bits >> 14) & 0x7F
    minor = (os_ver_bits >> 7) & 0x7F
    patch = os_ver_bits & 0x7F
    year = 2000 + ((patch_bits >> 4) & 0x7F)
    month = patch_bits & 0xF
    os_version = f"{major}.{minor}.{patch}" if os_ver_bits else None
    os_patch_level = f"{year:04d}-{month:02d}" if 1 <= month <= 12 else None
    return {"os_version": os_version, "os_patch_level": os_patch_level}


def inspect_boot_image(
    path: pathlib.Path,
    expected_partition_bytes: int = DEFAULT_BOOT_PARTITION_BYTES,
) -> dict[str, Any]:
    actual_size = path.stat().st_size
    require(
        actual_size == expected_partition_bytes,
        f"Boot image must be AVB-padded to {expected_partition_bytes} bytes (got {actual_size})",
    )
    with path.open("rb") as f:
        header = f.read(PAGE_SIZE)
        require(len(header) == PAGE_SIZE and header[:8] == b"ANDROID!", "Not Android boot image")
        kernel_bytes, ramdisk_bytes, os_ver_field, header_bytes = struct.unpack_from("<4I", header, 8)
        header_version = struct.unpack_from("<I", header, 40)[0]
        require(
            header_version == 4 and header_bytes == 1584 and ramdisk_bytes == 0,
            "Expected GKI boot v4 without ramdisk",
        )
        require(0 < kernel_bytes < actual_size - PAGE_SIZE, "Invalid kernel size")

        kernel_padded = page_align(kernel_bytes)
        ramdisk_padded = page_align(ramdisk_bytes)
        payload_bytes = PAGE_SIZE + kernel_padded + ramdisk_padded
        require(payload_bytes <= actual_size - AVB_FOOTER_BYTES, "Boot payload exceeds partition capacity")

        f.seek(PAGE_SIZE + 56)
        require(f.read(4) == b"ARM\x64", "Missing ARM64 Image magic")

        f.seek(-AVB_FOOTER_BYTES, 2)
        footer = f.read(AVB_FOOTER_BYTES)
        magic, major, minor, original_bytes, vbmeta_offset, vbmeta_bytes = struct.unpack(
            ">4sIIQQQ", footer[:36]
        )
        require(magic == b"AVBf" and major == 1 and minor == 0, "Invalid AVB footer")
        require(
            payload_bytes <= original_bytes <= vbmeta_offset,
            "Invalid AVB original_bytes or vbmeta_offset extent",
        )
        require(
            vbmeta_bytes > 0 and vbmeta_offset + vbmeta_bytes <= actual_size - AVB_FOOTER_BYTES,
            "AVB vbmeta exceeds partition footer boundary",
        )
        f.seek(vbmeta_offset)
        require(f.read(4) == b"AVB0", "Invalid vbmeta magic")

    free_before_vbmeta = vbmeta_offset - original_bytes
    free_after_vbmeta = (actual_size - AVB_FOOTER_BYTES) - (vbmeta_offset + vbmeta_bytes)
    utilization_pct = round((vbmeta_offset + vbmeta_bytes + AVB_FOOTER_BYTES) * 100.0 / actual_size, 2)
    decoded = decode_os_version(os_ver_field)

    return {
        "partition_bytes": actual_size,
        "header_version": header_version,
        "header_bytes": header_bytes,
        "header_padded_bytes": PAGE_SIZE,
        "kernel_bytes": kernel_bytes,
        "kernel_padded_bytes": kernel_padded,
        "ramdisk_bytes": ramdisk_bytes,
        "ramdisk_padded_bytes": ramdisk_padded,
        "payload_bytes": payload_bytes,
        "original_bytes": original_bytes,
        "avb_vbmeta_offset": vbmeta_offset,
        "avb_vbmeta_bytes": vbmeta_bytes,
        "avb_footer_bytes": AVB_FOOTER_BYTES,
        "free_before_vbmeta_bytes": free_before_vbmeta,
        "free_after_vbmeta_bytes": free_after_vbmeta,
        "partition_utilization_pct": utilization_pct,
        "exceeds_64mib_legacy_slot": original_bytes > LEGACY_BOOT_PARTITION_BYTES,
        "os_version_field": os_ver_field,
        "os_version": decoded["os_version"],
        "os_patch_level": decoded["os_patch_level"],
    }


def compare_boot_against_stock(
    candidate: dict[str, Any],
    stock_report: dict[str, Any],
) -> dict[str, Any]:
    """Compare candidate boot metrics against a stock OTA report (charon_ota or charon_ota_audit)."""
    partitions = stock_report.get("partitions")
    require(isinstance(partitions, dict) and "boot" in partitions, "Stock report missing boot partition")
    stock_boot = partitions["boot"]

    stock_bytes = int(stock_boot["bytes"])
    require(
        stock_bytes == candidate["partition_bytes"],
        f"Boot partition capacity mismatch: candidate={candidate['partition_bytes']} vs stock={stock_bytes}",
    )
    require(
        int(stock_boot.get("header_version", -1)) == candidate["header_version"],
        f"Boot header version mismatch: candidate={candidate['header_version']} vs stock={stock_boot.get('header_version')}",
    )
    require(
        int(stock_boot.get("ramdisk_bytes", -1)) == candidate["ramdisk_bytes"],
        f"Boot ramdisk mismatch: candidate={candidate['ramdisk_bytes']} vs stock={stock_boot.get('ramdisk_bytes')}",
    )
    require(
        candidate["avb_vbmeta_offset"] + candidate["avb_vbmeta_bytes"] + AVB_FOOTER_BYTES <= stock_bytes,
        "Candidate AVB layout exceeds stock boot partition size",
    )

    stock_os_field = stock_boot.get("os_version_field", stock_boot.get("encoded_os_version", 0))
    stock_decoded = decode_os_version(int(stock_os_field or 0))
    cand_spl = candidate.get("os_patch_level")
    stock_spl = stock_decoded["os_patch_level"]

    warnings: list[str] = []
    if cand_spl and stock_spl:
        if cand_spl == stock_spl:
            spl_relation = "equal"
        elif cand_spl < stock_spl:
            raise ValueError(
                f"Security patch level downgrade risk: candidate={cand_spl} < stock={stock_spl}"
            )
        else:
            spl_relation = "candidate_newer_keystore_upgrade_risk"
            warnings.append(
                f"Candidate boot patch level ({cand_spl}) is newer than stock ({stock_spl}); "
                "flashing boot-full.img directly may upgrade keystore SPL and block plain stock rollback."
            )
    else:
        spl_relation = "unknown"

    if candidate.get("exceeds_64mib_legacy_slot"):
        warnings.append(
            f"Candidate original_bytes ({candidate['original_bytes']}) exceeds 64 MiB; "
            f"safe only on verified {stock_bytes // (1024 * 1024)} MiB boot partitions."
        )

    return {
        "status": "passed",
        "stock_boot_bytes": stock_bytes,
        "candidate_boot_bytes": candidate["partition_bytes"],
        "stock_kernel_bytes": stock_boot.get("kernel_bytes"),
        "candidate_kernel_bytes": candidate["kernel_bytes"],
        "kernel_delta_bytes": (
            candidate["kernel_bytes"] - int(stock_boot["kernel_bytes"])
            if stock_boot.get("kernel_bytes") is not None
            else None
        ),
        "stock_os_patch_level": stock_spl,
        "candidate_os_patch_level": cand_spl,
        "patch_level_relation": spl_relation,
        "stock_has_init_boot": "init_boot" in partitions,
        "warnings": warnings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate GKI boot image capacity/AVB gate.")
    parser.add_argument("--boot", type=pathlib.Path, required=True)
    parser.add_argument("--stock-report", type=pathlib.Path)
    parser.add_argument("--partition-bytes", type=int, default=DEFAULT_BOOT_PARTITION_BYTES)
    args = parser.parse_args()

    info = inspect_boot_image(args.boot, expected_partition_bytes=args.partition_bytes)
    output: dict[str, Any] = {"boot": info}
    if args.stock_report:
        stock_data = json.loads(args.stock_report.read_text())
        output["stock_comparison"] = compare_boot_against_stock(info, stock_data)
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
