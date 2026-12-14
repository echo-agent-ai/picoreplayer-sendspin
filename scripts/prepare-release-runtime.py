#!/usr/bin/env python3
"""Prepare independent image and isolated-runtime checks on a native ARM64 runner."""

import argparse
import gzip
import json
import lzma
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/fixtures")]
from inspect_update_image import DEPLOYED_COMPATIBILITY, digest, inspect_image
from pcp_sendspin.build import debugfs_dump
from pcp_sendspin.patching import parse_mbr_partitions


def unpack_tcz(archive, directory):
    subprocess.run(["unsquashfs", "-no-progress", "-d", directory, archive], check=True,
                   stdout=subprocess.DEVNULL)


def prepare_stock(archive, stock):
    if digest(archive) != DEPLOYED_COMPATIBILITY["base_image_sha256"]:
        raise ValueError("Stock image SHA-256 mismatch")
    stock.mkdir(parents=True)
    with lzma.open(archive, "rb") as image:
        fat, linux = parse_mbr_partitions(image.read(512))
        for partition, kind, name in ((fat, 0x0C, "boot.fat"), (linux, 0x83, "partition.ext4")):
            if partition.type_code != kind:
                raise ValueError("Unexpected stock partitions")
            image.seek(partition.byte_offset)
            data = image.read(partition.byte_length)
            if len(data) != partition.byte_length:
                raise ValueError("Truncated stock partition")
            (stock / name).write_bytes(data)
            del data
    root_archive = stock / "rootfs-pCP64-16.1.gz"
    subprocess.run(["mcopy", "-i", stock / "boot.fat", "::/" + root_archive.name, root_archive], check=True)
    rootfs = stock / "rootfs"
    rootfs.mkdir()
    # Only userspace executable and library trees; no root, device nodes or mounts.
    subprocess.run(["cpio", "-id", "--quiet", "--no-absolute-filenames", "--no-preserve-owner",
                    "bin/*", "lib/*", "usr/bin/*", "usr/lib/*"], cwd=rootfs,
                   input=gzip.decompress(root_archive.read_bytes()), check=True)
    for package in ("libasound", "openssl", "pcp", "pcp-base"):
        tcz = stock / (package + ".tcz")
        debugfs_dump(stock / "partition.ext4", "/tce/optional/" + tcz.name, tcz)
        unpack_tcz(tcz, stock / package)


def prepare_runtime(artifacts, release, work, *, test_trust=False):
    work.mkdir(parents=True, exist_ok=True)
    packages = artifacts / "cpp-player/runtime-packages-16"
    stock = artifacts / "cpp-player/stock-inspection"
    if any(work.iterdir()) or stock.exists() or packages.exists():
        raise ValueError("Use an empty work directory and fresh stock-inspection/runtime-packages-16 paths")
    prepare_stock(artifacts / "cache/piCorePlayer11.1.0-64Bit.img.xz", stock)
    checks = inspect_image(release, artifacts, work, mode="test" if test_trust else "portable")

    lock = json.loads((ROOT / "pcp_sendspin/cpp_inputs.json").read_text())
    packages.mkdir()
    for row in lock["runtime_extensions"]:
        tcz = work / "dump/tce/optional" / row["name"]
        if digest(tcz) != row["sha256"]:
            raise ValueError("Runtime package SHA-256 mismatch: " + tcz.name)
        unpack_tcz(tcz, packages / tcz.stem)
    checks["runtime_packages_extracted"] = len(lock["runtime_extensions"])
    checks["stock_rootfs_sha256"] = digest(stock / "rootfs-pCP64-16.1.gz")
    (work / "inspection.json").write_text(json.dumps(checks, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts-root", type=Path, required=True)
    parser.add_argument("--release-dir", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--test-trust", action="store_true",
                        help="Require the installed key to match this disposable checkout, not production")
    args = parser.parse_args()
    prepare_runtime(args.artifacts_root.resolve(), args.release_dir.resolve(), args.work_dir.resolve(),
                    test_trust=args.test_trust)
    print(args.work_dir / "inspection.json")


if __name__ == "__main__":
    main()
