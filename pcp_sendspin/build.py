"""Reproducible no-root image builder for piCorePlayer + Sendspin."""

from __future__ import annotations

import argparse
import ctypes
import ctypes.util
from dataclasses import asdict, dataclass, replace
import gzip
import hashlib
import io
import json
import _lzma
import lzma
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
from typing import Callable
from urllib.request import Request, urlopen

from .patching import (
    MbrPartition,
    parse_mbr_partitions,
    patch_diagnostics_logs,
    patch_navigation,
    patch_startup,
)


class BuildError(RuntimeError):
    """Raised when an input or generated image violates a build invariant."""


@dataclass(frozen=True)
class ReleaseProfile:
    name: str
    pcp_version: str
    image_url: str
    image_sha256: str
    stock_web_extension: str
    sendspin_version: str
    sendspin_url: str | None
    sendspin_sha256: str
    sendspin_binary_name: str
    sendspin_cli_revision: str
    sendspin_library_revision: str
    sendspin_go_version: str
    sendspin_patch_path: str | None
    sendspin_patch_sha256: str | None
    sendspin_cli_patch_path: str | None
    sendspin_cli_patch_sha256: str | None
    sendspin_builder_path: str | None = None
    sendspin_builder_sha256: str | None = None
    sendspin_binary_sha256: str | None = None
    sendspin_builder_image: str | None = None
    sendspin_go_archive_sha256: str | None = None
    sendspin_native_input_sha256s: tuple[str, ...] = ()
    sendspin_cgo_cflags: str | None = None
    sendspin_cgo_ldflags: str | None = None
    artifact_version: str | None = None
    buildable_with_current_overlays: bool = False
    superseded_by: str | None = (
        "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.5-diagnostics.1"
    )


RELEASES = {
    "pcp-11.1.0-sendspin-0.1.1": ReleaseProfile(
        name="pcp-11.1.0-sendspin-0.1.1",
        pcp_version="11.1.0",
        image_url=(
            "https://repo.pcplayer.org/insitu/piCorePlayer11.1.0/"
            "piCorePlayer11.1.0-64Bit.img.xz"
        ),
        image_sha256="89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9",
        stock_web_extension="pcp-11.1.0-www.tcz",
        sendspin_version="v0.1.1",
        sendspin_url=(
            "https://github.com/Sendspin/sendspin-go-cli/releases/download/v0.1.1/"
            "sendspin-player-linux-arm64.tar.gz"
        ),
        sendspin_sha256="46f4cc74c01ba98597d27efeb7dbe820c400e27232c5728144e24b3fa08dbbaa",
        sendspin_binary_name="sendspin-player-linux-arm64",
        sendspin_cli_revision="5a382d305513f29b5093b73522bbc3b4650a1cb2",
        sendspin_library_revision="830294f67f2a19607a7cdab0e11a3a3f71bd2749",
        sendspin_go_version="go1.24.13",
        sendspin_patch_path=None,
        sendspin_patch_sha256=None,
        sendspin_cli_patch_path=None,
        sendspin_cli_patch_sha256=None,
    ),
    "pcp-11.1.0-sendspin-0.1.1-pcp-artwork-fix.1": ReleaseProfile(
        name="pcp-11.1.0-sendspin-0.1.1-pcp-artwork-fix.1",
        pcp_version="11.1.0",
        image_url=(
            "https://repo.pcplayer.org/insitu/piCorePlayer11.1.0/"
            "piCorePlayer11.1.0-64Bit.img.xz"
        ),
        image_sha256="89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9",
        stock_web_extension="pcp-11.1.0-www.tcz",
        sendspin_version="v0.1.1-pcp-artwork-fix.1",
        sendspin_url=None,
        sendspin_sha256="48344df930258fb0eb9024a0e32036a7846630ca2ce161f5c6e38b835326d3d6",
        sendspin_binary_name="sendspin-player-linux-arm64",
        sendspin_cli_revision="5a382d305513f29b5093b73522bbc3b4650a1cb2",
        sendspin_library_revision="830294f67f2a19607a7cdab0e11a3a3f71bd2749",
        sendspin_go_version="go1.25.12",
        sendspin_patch_path="patches/sendspin-go-v1.8.2-artwork-role-fix.patch",
        sendspin_patch_sha256=(
            "e325666d49e56f0747e401f1a1656728fa9af1ebce93af72e92664b9acb97615"
        ),
        sendspin_cli_patch_path=None,
        sendspin_cli_patch_sha256=None,
    ),
    "pcp-11.1.0-sendspin-0.1.1-pcp-volume-safety-fix.1": ReleaseProfile(
        name="pcp-11.1.0-sendspin-0.1.1-pcp-volume-safety-fix.1",
        pcp_version="11.1.0",
        image_url=(
            "https://repo.pcplayer.org/insitu/piCorePlayer11.1.0/"
            "piCorePlayer11.1.0-64Bit.img.xz"
        ),
        image_sha256="89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9",
        stock_web_extension="pcp-11.1.0-www.tcz",
        sendspin_version="v0.1.1-pcp-volume-safety-fix.1",
        sendspin_url=None,
        sendspin_sha256="b3b6387243f0962f8ff325e881c696eb82973956f7df17a073a67b9fbd3e774f",
        sendspin_binary_name="sendspin-player-linux-arm64",
        sendspin_cli_revision="5a382d305513f29b5093b73522bbc3b4650a1cb2",
        sendspin_library_revision="830294f67f2a19607a7cdab0e11a3a3f71bd2749",
        sendspin_go_version="go1.25.12",
        sendspin_patch_path="patches/sendspin-go-v1.8.2-pcp-safety-fixes.patch",
        sendspin_patch_sha256=(
            "6a595cf76f9153a2ecd08d25a13e00b511007c7b0066df4d3ba64828b486b290"
        ),
        sendspin_cli_patch_path="patches/sendspin-go-cli-v0.1.1-volume-safety.patch",
        sendspin_cli_patch_sha256=(
            "8e3c3a0194fff0f94c51f7aae4fcb306d93c18eac9dad2d4e2eaf17f0fd816d0"
        ),
    ),
    "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-safety-fix.2": ReleaseProfile(
        name="pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-safety-fix.2",
        pcp_version="11.1.0",
        image_url=(
            "https://repo.pcplayer.org/insitu/piCorePlayer11.1.0/"
            "piCorePlayer11.1.0-64Bit.img.xz"
        ),
        image_sha256="89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9",
        stock_web_extension="pcp-11.1.0-www.tcz",
        sendspin_version="v0.1.1-pcp-equalizer-safety-fix.2",
        sendspin_url=None,
        sendspin_sha256="d1eb42d580545f9113108bc377332712b6444eff4d0570a49c57e20a35c7a236",
        sendspin_binary_name="sendspin-player-linux-arm64",
        sendspin_cli_revision="5a382d305513f29b5093b73522bbc3b4650a1cb2",
        sendspin_library_revision="830294f67f2a19607a7cdab0e11a3a3f71bd2749",
        sendspin_go_version="go1.25.12",
        sendspin_patch_path=(
            "patches/sendspin-go-v1.8.2-pcp-equalizer-safety-fixes.patch"
        ),
        sendspin_patch_sha256=(
            "0f966e051a703c261f2c97b3323e9b9a47dbc4debc0b48e77028f9045c4362c7"
        ),
        sendspin_cli_patch_path=(
            "patches/sendspin-go-cli-v0.1.1-equalizer-safety.patch"
        ),
        sendspin_cli_patch_sha256=(
            "ff30f1b7b9f1afed4d39ff53c711c9b8aba142e5d72eb16e94f59d9a4a14ee40"
        ),
    ),
    "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.3": ReleaseProfile(
        name="pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.3",
        pcp_version="11.1.0",
        image_url=(
            "https://repo.pcplayer.org/insitu/piCorePlayer11.1.0/"
            "piCorePlayer11.1.0-64Bit.img.xz"
        ),
        image_sha256="89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9",
        stock_web_extension="pcp-11.1.0-www.tcz",
        sendspin_version="v0.1.1-pcp-equalizer-dropdown.3",
        sendspin_url=None,
        sendspin_sha256="e8d0d19aed3dae07751cc11bd6adabe8c5ed8fef8769c72017a4f28a47066d4e",
        sendspin_binary_name="sendspin-player-linux-arm64",
        sendspin_cli_revision="5a382d305513f29b5093b73522bbc3b4650a1cb2",
        sendspin_library_revision="830294f67f2a19607a7cdab0e11a3a3f71bd2749",
        sendspin_go_version="go1.25.12",
        sendspin_patch_path=(
            "patches/sendspin-go-v1.8.2-pcp-equalizer-dropdown.3.patch"
        ),
        sendspin_patch_sha256=(
            "bf356aed4130625a749da5713978ad7d92bc8dadb6d78c9275b3bf4db8fb8038"
        ),
        sendspin_cli_patch_path=(
            "patches/sendspin-go-cli-v0.1.1-equalizer-dropdown.patch"
        ),
        sendspin_cli_patch_sha256=(
            "cdd9f4ccc02b15374d43c407acc78f51f1afcb142b1ce522547fa616731b2c67"
        ),
    ),
    "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.4": ReleaseProfile(
        name="pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.4",
        pcp_version="11.1.0",
        image_url=(
            "https://repo.pcplayer.org/insitu/piCorePlayer11.1.0/"
            "piCorePlayer11.1.0-64Bit.img.xz"
        ),
        image_sha256="89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9",
        stock_web_extension="pcp-11.1.0-www.tcz",
        sendspin_version="v0.1.1-pcp-equalizer-dropdown.4",
        sendspin_url=None,
        sendspin_sha256="a546694bbd53be1d4fa7c1608f20dc387b20ad8787e4272bf65f5e4cdd7ab7c5",
        sendspin_binary_name="sendspin-player-linux-arm64",
        sendspin_cli_revision="5a382d305513f29b5093b73522bbc3b4650a1cb2",
        sendspin_library_revision="830294f67f2a19607a7cdab0e11a3a3f71bd2749",
        sendspin_go_version="go1.25.12",
        sendspin_patch_path=(
            "patches/sendspin-go-v1.8.2-pcp-equalizer-dropdown-fixes.patch"
        ),
        sendspin_patch_sha256=(
            "9438737be20fc439206c0402fb55415519548713e532121d0b210e340d5dace6"
        ),
        sendspin_cli_patch_path=(
            "patches/sendspin-go-cli-v0.1.1-equalizer-dropdown.patch"
        ),
        sendspin_cli_patch_sha256=(
            "cdd9f4ccc02b15374d43c407acc78f51f1afcb142b1ce522547fa616731b2c67"
        ),
        sendspin_builder_path="scripts/build-sendspin-player.sh",
        sendspin_builder_sha256=(
            "aad701599708b2c80fad30867f00fa0da04c2b2abd69036cbf40a645ecb90714"
        ),
        sendspin_binary_sha256=(
            "02152f4fc1892253030676d05faa3100af147cc0fd7b203f6e0521cbc388d322"
        ),
        sendspin_builder_image=(
            "golang@sha256:b8bae5bd9ba9b1f89b635c91c24cc75cea335a16fb5076310f38566fc674b1ec"
        ),
        sendspin_go_archive_sha256=(
            "8b5884aef89600aef5b0b051fb971f11f49bb996521e911f30f02a66884f7bd2"
        ),
        sendspin_native_input_sha256s=(
            "a7efb06da15cc7f1ffff62bfdd77ba43f2a2065b8b59185ad1d14031c5a9e354",
            "2d55c5f4a0e965f6bd71ed1bb6951ec477b996f65b3830930fe04f2b2fbe6dd7",
        ),
        sendspin_cgo_cflags="-O2 -g -I/work/sysroot/usr/include/opus",
        sendspin_cgo_ldflags="-L/work/sysroot/usr/lib/aarch64-linux-gnu",
        buildable_with_current_overlays=False,
        superseded_by=(
            "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.5"
        ),
    ),
    "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.5": ReleaseProfile(
        name="pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.5",
        pcp_version="11.1.0",
        image_url=(
            "https://repo.pcplayer.org/insitu/piCorePlayer11.1.0/"
            "piCorePlayer11.1.0-64Bit.img.xz"
        ),
        image_sha256="89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9",
        stock_web_extension="pcp-11.1.0-www.tcz",
        sendspin_version="v0.1.1-pcp-equalizer-dropdown.5",
        sendspin_url=None,
        sendspin_sha256="5d7f2ed4c499287dc6354229413af441f74638568b1a125d3ca8cd224e4abc9d",
        sendspin_binary_name="sendspin-player-linux-arm64",
        sendspin_cli_revision="5a382d305513f29b5093b73522bbc3b4650a1cb2",
        sendspin_library_revision="830294f67f2a19607a7cdab0e11a3a3f71bd2749",
        sendspin_go_version="go1.25.12",
        sendspin_patch_path=(
            "patches/sendspin-go-v1.8.2-pcp-equalizer-dropdown-fixes.patch"
        ),
        sendspin_patch_sha256=(
            "9438737be20fc439206c0402fb55415519548713e532121d0b210e340d5dace6"
        ),
        sendspin_cli_patch_path=(
            "patches/sendspin-go-cli-v0.1.1-equalizer-dropdown.patch"
        ),
        sendspin_cli_patch_sha256=(
            "cdd9f4ccc02b15374d43c407acc78f51f1afcb142b1ce522547fa616731b2c67"
        ),
        sendspin_builder_path="scripts/build-sendspin-player.sh",
        sendspin_builder_sha256=(
            "aad701599708b2c80fad30867f00fa0da04c2b2abd69036cbf40a645ecb90714"
        ),
        sendspin_binary_sha256=(
            "f1594d8138d8bc3b8f91fdec6838f64833a0f56b9903a925495a976342cb0649"
        ),
        sendspin_builder_image=(
            "golang@sha256:b8bae5bd9ba9b1f89b635c91c24cc75cea335a16fb5076310f38566fc674b1ec"
        ),
        sendspin_go_archive_sha256=(
            "8b5884aef89600aef5b0b051fb971f11f49bb996521e911f30f02a66884f7bd2"
        ),
        sendspin_native_input_sha256s=(
            "a7efb06da15cc7f1ffff62bfdd77ba43f2a2065b8b59185ad1d14031c5a9e354",
            "2d55c5f4a0e965f6bd71ed1bb6951ec477b996f65b3830930fe04f2b2fbe6dd7",
        ),
        sendspin_cgo_cflags="-O2 -g -I/work/sysroot/usr/include/opus",
        sendspin_cgo_ldflags="-L/work/sysroot/usr/lib/aarch64-linux-gnu",
        buildable_with_current_overlays=True,
        superseded_by=None,
    ),
}

_DROPDOWN_5_PROFILE = "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.5"
_DIAGNOSTICS_PROFILE = f"{_DROPDOWN_5_PROFILE}-diagnostics.1"
RELEASES[_DROPDOWN_5_PROFILE] = replace(
    RELEASES[_DROPDOWN_5_PROFILE],
    buildable_with_current_overlays=False,
    superseded_by=_DIAGNOSTICS_PROFILE,
)
RELEASES[_DIAGNOSTICS_PROFILE] = replace(
    RELEASES[_DROPDOWN_5_PROFILE],
    name=_DIAGNOSTICS_PROFILE,
    artifact_version="v0.1.1-pcp-equalizer-dropdown.5-diagnostics.1",
    buildable_with_current_overlays=True,
    superseded_by=None,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_OVERLAY = PROJECT_ROOT / "overlay/runtime"
WWW_OVERLAY = PROJECT_ROOT / "overlay/www"
CUSTOM_EXTENSIONS = ("pcp-sendspin.tcz", "pcp-sendspin-www.tcz")


def image_output_base(profile: ReleaseProfile) -> str:
    artifact_version = profile.artifact_version or profile.sendspin_version
    return f"piCorePlayer{profile.pcp_version}-sendspin-{artifact_version}-arm64"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_tree(root: Path) -> str:
    """Hash a directory tree's relative paths, types, modes, and payloads."""

    digest = hashlib.sha256()
    for path in sorted(root.rglob("*"), key=lambda item: item.relative_to(root).as_posix()):
        relative = path.relative_to(root).as_posix().encode()
        mode = path.lstat().st_mode & 0o7777
        if path.is_symlink():
            kind = b"symlink"
            payload = os.readlink(path).encode()
        elif path.is_dir():
            kind = b"directory"
            payload = b""
        elif path.is_file():
            kind = b"file"
            payload = bytes.fromhex(sha256_file(path))
        else:
            raise BuildError(f"unsupported project input type: {path}")
        for value in (kind, relative, f"{mode:o}".encode(), payload):
            digest.update(value)
            digest.update(b"\0")
    return digest.hexdigest()


def rebuild_source_paths(
    profile: ReleaseProfile,
    *,
    project_root: Path | None = None,
) -> list[Path]:
    """Return the minimal project-controlled source closure for an image rebuild."""

    root = (project_root or PROJECT_ROOT).resolve()
    relative_inputs = [
        "pcp_sendspin/__init__.py",
        "pcp_sendspin/build.py",
        "pcp_sendspin/patching.py",
        "pcp_sendspin/source_bundle.py",
        "overlay/runtime",
        "overlay/www",
        "scripts/build.sh",
        "scripts/build-image-clean-room.sh",
    ]
    for optional in (
        profile.sendspin_builder_path,
        profile.sendspin_patch_path,
        profile.sendspin_cli_patch_path,
    ):
        if optional is not None:
            relative_inputs.append(optional)

    def validate_source(source: Path, relative: str) -> bool:
        try:
            stat_result = source.lstat()
        except FileNotFoundError as error:
            raise BuildError(f"rebuild source is missing: {relative}") from error
        if stat.S_ISLNK(stat_result.st_mode):
            raise BuildError(f"rebuild source must not be a symbolic link: {relative}")
        if not stat.S_ISREG(stat_result.st_mode) and not stat.S_ISDIR(stat_result.st_mode):
            raise BuildError(f"unsupported rebuild source type: {source}")
        if stat_result.st_mode & (stat.S_ISUID | stat.S_ISGID | stat.S_ISVTX):
            raise BuildError(f"special mode bits are not allowed on rebuild source: {relative}")

        resolved = source.resolve(strict=True)
        try:
            resolved.relative_to(root)
        except ValueError as error:
            raise BuildError(f"rebuild source escapes the project root: {relative}") from error
        return stat.S_ISDIR(stat_result.st_mode)

    selected: set[Path] = set()
    for relative in relative_inputs:
        source = root / relative
        is_directory = validate_source(source, relative)
        selected.add(source)
        if is_directory:
            for descendant in source.rglob("*"):
                descendant_relative = descendant.relative_to(root).as_posix()
                validate_source(descendant, descendant_relative)
                selected.add(descendant)
    return sorted(selected, key=lambda path: path.relative_to(root).as_posix())


def _rebuild_source_bundle_bytes(
    profile: ReleaseProfile,
    *,
    project_root: Path | None = None,
) -> bytes:
    root = (project_root or PROJECT_ROOT).resolve()
    tar_payload = io.BytesIO()
    with tarfile.open(fileobj=tar_payload, mode="w", format=tarfile.GNU_FORMAT) as archive:
        for source in rebuild_source_paths(profile, project_root=root):
            relative = source.relative_to(root).as_posix()
            info = tarfile.TarInfo(f"picoreplayer-sendspin/{relative}")
            stat_result = source.lstat()
            info.mode = stat_result.st_mode & 0o7777
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            info.mtime = 0
            if stat.S_ISLNK(stat_result.st_mode):
                raise BuildError(f"rebuild source became a symbolic link: {source}")
            if stat.S_ISDIR(stat_result.st_mode):
                info.type = tarfile.DIRTYPE
                archive.addfile(info)
            elif stat.S_ISREG(stat_result.st_mode):
                payload = source.read_bytes()
                info.size = len(payload)
                archive.addfile(info, io.BytesIO(payload))
            else:
                raise BuildError(f"unsupported rebuild source type: {source}")

    compressed = io.BytesIO()
    with gzip.GzipFile(
        filename="", mode="wb", fileobj=compressed, compresslevel=9, mtime=0
    ) as stream:
        stream.write(tar_payload.getvalue())
    return compressed.getvalue()


def write_rebuild_source_bundle(
    profile: ReleaseProfile,
    destination: Path,
    *,
    project_root: Path | None = None,
) -> None:
    """Write a deterministic archive containing every project-controlled rebuild input."""

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    try:
        temporary.write_bytes(
            _rebuild_source_bundle_bytes(profile, project_root=project_root)
        )
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def project_input_provenance(
    profile: ReleaseProfile,
    *,
    project_root: Path | None = None,
) -> dict[str, object]:
    """Describe the exact checkout bytes used by an image build."""

    root = (project_root or PROJECT_ROOT).resolve()
    git_revision: str | None = None
    git_dirty: bool | None = None
    git_status_sha256: str | None = None
    revision = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if revision.returncode == 0:
        git_revision = revision.stdout.strip()
        status = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain=v1", "--untracked-files=all"],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if status.returncode == 0:
            git_dirty = bool(status.stdout)
            git_status_sha256 = hashlib.sha256(status.stdout.encode()).hexdigest()

    inputs: dict[str, object] = {
        "git_revision": git_revision,
        "git_dirty": git_dirty,
        "git_status_sha256": git_status_sha256,
        "rebuild_source_sha256": hashlib.sha256(
            _rebuild_source_bundle_bytes(profile, project_root=root)
        ).hexdigest(),
        "build_module_sha256": sha256_file(root / "pcp_sendspin/build.py"),
        "patching_module_sha256": sha256_file(root / "pcp_sendspin/patching.py"),
        "runtime_overlay_tree_sha256": sha256_tree(root / "overlay/runtime"),
        "www_overlay_tree_sha256": sha256_tree(root / "overlay/www"),
    }
    if profile.sendspin_builder_path is not None:
        inputs["sendspin_builder_sha256"] = sha256_file(
            root / profile.sendspin_builder_path
        )
    return inputs


def md5_file(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_sha256(path: Path, expected: str, label: str) -> None:
    actual = sha256_file(path)
    if actual != expected:
        raise BuildError(
            f"SHA-256 mismatch for {label}: expected {expected}, got {actual} ({path})"
        )


def verify_release_patch_provenance(profile: ReleaseProfile) -> None:
    """Bind recorded source-patch hashes to the exact tracked patch files."""

    patch_records = (
        ("Sendspin library patch", profile.sendspin_patch_path, profile.sendspin_patch_sha256),
        (
            "Sendspin CLI patch",
            profile.sendspin_cli_patch_path,
            profile.sendspin_cli_patch_sha256,
        ),
    )
    for label, relative_path, expected_hash in patch_records:
        if (relative_path is None) != (expected_hash is None):
            raise BuildError(f"{label} path and SHA-256 must either both be set or both be absent")
        if relative_path is None:
            continue
        assert expected_hash is not None
        patch_path = (PROJECT_ROOT / relative_path).resolve()
        try:
            patch_path.relative_to(PROJECT_ROOT.resolve())
        except ValueError as error:
            raise BuildError(f"{label} escapes the project root: {relative_path}") from error
        if not patch_path.is_file():
            raise BuildError(f"{label} not found: {patch_path}")
        verify_sha256(patch_path, expected_hash, label)


def patch_onboot(source: str, stock_web_extension: str) -> str:
    lines = source.splitlines()
    if any(extension in lines for extension in CUSTOM_EXTENSIONS):
        raise BuildError("onboot.lst already contains a pcp-sendspin extension")
    count = lines.count(stock_web_extension)
    if count != 1:
        raise BuildError(
            f"stock web extension must occur exactly once in onboot.lst; found {count}"
        )
    index = lines.index(stock_web_extension) + 1
    lines[index:index] = list(CUSTOM_EXTENSIONS)
    return "\n".join(lines) + "\n"


def rewrite_tar_member(
    source_path: Path,
    output_path: Path,
    member_name: str,
    transform: Callable[[bytes], bytes],
) -> None:
    """Rewrite one gzip-compressed tar member while preserving archive metadata."""

    with tarfile.open(source_path, "r:gz") as source:
        members = source.getmembers()
        matches = [member for member in members if member.name == member_name]
        if len(matches) != 1:
            raise BuildError(
                f"tar member {member_name!r} must occur exactly once; found {len(matches)}"
            )
        uncompressed = io.BytesIO()
        with tarfile.open(
            fileobj=uncompressed, mode="w", format=tarfile.PAX_FORMAT
        ) as destination:
            for member in members:
                extracted = source.extractfile(member) if member.isfile() else None
                data = extracted.read() if extracted is not None else None
                if member.name == member_name:
                    assert data is not None
                    data = transform(data)
                    member.size = len(data)
                destination.addfile(member, io.BytesIO(data) if data is not None else None)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("wb") as raw_output:
        with gzip.GzipFile(
            filename="", mode="wb", fileobj=raw_output, compresslevel=9, mtime=0
        ) as compressed:
            compressed.write(uncompressed.getvalue())


def run(
    command: list[str],
    *,
    cwd: Path | None = None,
    capture: bool = False,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=cwd,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
        env=env,
        check=False,
    )
    if result.returncode != 0:
        detail = ""
        if capture:
            detail = f"\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        raise BuildError(f"command failed ({result.returncode}): {' '.join(command)}{detail}")
    return result


def require_commands(commands: tuple[str, ...]) -> None:
    missing = [command for command in commands if shutil.which(command) is None]
    if missing:
        raise BuildError(f"missing required build commands: {', '.join(missing)}")


def image_toolchain_provenance() -> dict[str, object]:
    """Record exact host binaries and runtime versions that construct the image."""

    liblzma_name = ctypes.util.find_library("lzma")
    if liblzma_name is None:
        raise BuildError("could not identify the liblzma runtime")
    liblzma = ctypes.CDLL(liblzma_name)
    version_function = liblzma.lzma_version_string
    version_function.restype = ctypes.c_char_p
    raw_version = version_function()
    if raw_version is None:
        raise BuildError("liblzma did not report a runtime version")
    loaded_liblzma = None
    maps = Path("/proc/self/maps")
    if maps.is_file():
        for line in maps.read_text().splitlines():
            candidate = line.split()[-1]
            if "liblzma.so" in candidate and Path(candidate).is_file():
                loaded_liblzma = Path(candidate).resolve()
                break
    if loaded_liblzma is None:
        raise BuildError("could not locate the loaded liblzma shared object")

    python_executable = Path(sys.executable).resolve()
    lzma_extension_name = getattr(_lzma, "__file__", None)
    lzma_extension = (
        Path(lzma_extension_name).resolve()
        if lzma_extension_name is not None
        else python_executable
    )
    provenance: dict[str, object] = {
        "python": {
            "implementation": sys.implementation.name,
            "version": sys.version.replace("\n", " "),
            "executable_sha256": sha256_file(python_executable),
            "lzma_extension_kind": (
                "shared-object" if lzma_extension_name is not None else "builtin"
            ),
            "lzma_extension_sha256": sha256_file(lzma_extension),
            "liblzma_version": raw_version.decode("ascii"),
            "liblzma_sha256": sha256_file(loaded_liblzma),
        }
    }
    version_arguments = {
        "debugfs": ("-V",),
        "e2fsck": ("-V",),
        "mksquashfs": ("-version",),
        "unsquashfs": ("-version",),
    }
    for command, arguments in version_arguments.items():
        executable_name = shutil.which(command)
        if executable_name is None:
            raise BuildError(f"missing required build command: {command}")
        executable = Path(executable_name).resolve()
        result = subprocess.run(
            [str(executable), *arguments],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        version = result.stdout.strip()
        if not version:
            raise BuildError(f"could not record {command} version")
        provenance[command] = {
            "version": version,
            "version_exit_code": result.returncode,
            "binary_sha256": sha256_file(executable),
        }
    return provenance


def download(url: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    request = Request(url, headers={"User-Agent": "pcp-sendspin-builder/0.1"})
    try:
        with urlopen(request, timeout=120) as response, temporary.open("wb") as output:
            shutil.copyfileobj(response, output)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def obtain_artifact(
    provided: Path | None,
    url: str | None,
    expected_hash: str,
    cache_dir: Path,
    label: str,
    option_name: str,
) -> Path:
    if provided is not None:
        artifact = provided.resolve()
    else:
        if url is None:
            raise BuildError(f"{label} is local-only; provide it with {option_name}")
        filename = url.rsplit("/", 1)[-1]
        artifact = cache_dir / filename
        if not artifact.exists():
            print(f"Downloading {label}: {url}")
            download(url, artifact)
    if not artifact.is_file():
        raise BuildError(f"{label} not found: {artifact}")
    verify_sha256(artifact, expected_hash, label)
    return artifact


def build_profile_sendspin(
    profile: ReleaseProfile,
    cache_dir: Path,
    *,
    project_root: Path | None = None,
) -> Path:
    """Build and verify a profile's local Sendspin archive in a clean container."""

    if profile.sendspin_builder_path is None or profile.sendspin_builder_sha256 is None:
        raise BuildError("release profile does not define a Sendspin player builder")
    root = (project_root or PROJECT_ROOT).resolve()
    builder = (root / profile.sendspin_builder_path).resolve()
    try:
        builder.relative_to(root)
    except ValueError as error:
        raise BuildError(
            f"Sendspin player builder escapes the project root: {profile.sendspin_builder_path}"
        ) from error
    if not builder.is_file() or not os.access(builder, os.X_OK):
        raise BuildError(f"Sendspin player builder is missing or not executable: {builder}")
    verify_sha256(builder, profile.sendspin_builder_sha256, "Sendspin player builder")

    cache_dir.mkdir(parents=True, exist_ok=True)
    archive_name = f"{profile.sendspin_binary_name}-{profile.sendspin_version}.tar.gz"
    cached = cache_dir / archive_name
    if cached.exists():
        verify_sha256(cached, profile.sendspin_sha256, "Sendspin player")
        return cached

    with tempfile.TemporaryDirectory(prefix=f".{profile.name}-", dir=cache_dir) as temporary:
        output_dir = Path(temporary)
        result = subprocess.run(
            [str(builder), profile.sendspin_version, str(output_dir)],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        if result.returncode != 0:
            raise BuildError(
                "Sendspin player builder failed: "
                f"{result.stdout}{result.stderr}"
            )
        generated = output_dir / archive_name
        if not generated.is_file():
            raise BuildError(f"Sendspin player builder did not create {archive_name}")
        verify_sha256(generated, profile.sendspin_sha256, "Sendspin player")
        generated.replace(cached)
    return cached


def select_linux_partition(image: Path) -> MbrPartition:
    with image.open("rb") as stream:
        partitions = parse_mbr_partitions(stream.read(512))
    linux = [partition for partition in partitions if partition.type_code == 0x83]
    if len(linux) != 1:
        raise BuildError(f"expected exactly one Linux MBR partition; found {len(linux)}")
    partition = linux[0]
    if image.stat().st_size < partition.byte_offset + partition.byte_length:
        raise BuildError("Linux partition extends beyond the image file")
    return partition


def copy_region(source: Path, destination: Path, offset: int, length: int) -> None:
    with source.open("rb") as input_stream, destination.open("wb") as output_stream:
        input_stream.seek(offset)
        remaining = length
        while remaining:
            chunk = input_stream.read(min(1024 * 1024, remaining))
            if not chunk:
                raise BuildError("unexpected end of image while extracting partition")
            output_stream.write(chunk)
            remaining -= len(chunk)


def splice_region(source: Path, destination: Path, offset: int, expected_length: int) -> None:
    if source.stat().st_size != expected_length:
        raise BuildError(
            f"modified partition size changed: expected {expected_length}, got {source.stat().st_size}"
        )
    with source.open("rb") as input_stream, destination.open("r+b") as output_stream:
        output_stream.seek(offset)
        shutil.copyfileobj(input_stream, output_stream, length=1024 * 1024)


def debugfs_quote(value: str | Path) -> str:
    """Quote one debugfs command argument without invoking a shell."""
    text = str(value)
    if any(char in text for char in ("\x00", "\n", "\r")):
        raise BuildError("debugfs paths cannot contain NUL or newlines")
    # debugfs' own command parser does not reliably escape these delimiters;
    # reject them rather than emitting a command with changed argument boundaries.
    if '"' in text or "\\" in text:
        raise BuildError("debugfs paths cannot contain double quotes or backslashes")
    return f'"{text}"'


def debugfs_dump(filesystem: Path, remote_path: str, local_path: Path) -> None:
    local_path.parent.mkdir(parents=True, exist_ok=True)
    local_path.unlink(missing_ok=True)
    result = run(
        ["debugfs", "-R", f"dump -p {debugfs_quote(remote_path)} {debugfs_quote(local_path)}", str(filesystem)],
        capture=True,
    )
    if not local_path.exists():
        raise BuildError(
            f"debugfs did not dump {remote_path} from {filesystem}: {result.stderr}"
        )


def debugfs_replace(filesystem: Path, remote_path: str, local_path: Path) -> None:
    deterministic_env = {**os.environ, "E2FSPROGS_FAKE_TIME": "1"}
    remove = subprocess.run(
        ["debugfs", "-w", "-R", f"rm {debugfs_quote(remote_path)}", str(filesystem)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=deterministic_env,
        check=False,
    )
    if remove.returncode != 0 and "File not found" not in (remove.stdout + remove.stderr):
        raise BuildError(f"failed to remove {remote_path}: {remove.stdout}{remove.stderr}")
    run(
        ["debugfs", "-w", "-R", f"write {debugfs_quote(local_path)} {debugfs_quote(remote_path)}", str(filesystem)],
        capture=True,
        env=deterministic_env,
    )


def debugfs_mkdir(filesystem: Path, remote_path: str) -> None:
    deterministic_env = {**os.environ, "E2FSPROGS_FAKE_TIME": "1"}
    result = subprocess.run(
        ["debugfs", "-w", "-R", f"mkdir {debugfs_quote(remote_path)}", str(filesystem)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=deterministic_env,
        check=False,
    )
    combined = result.stdout + result.stderr
    if result.returncode != 0 and "File exists" not in combined:
        raise BuildError(f"failed to create {remote_path}: {combined}")


def normalize_ext4_timestamps(filesystem: Path, remote_paths: list[str], work: Path) -> None:
    """Normalize timestamps changed by debugfs so repeated builds are byte-stable."""

    commands = work / "debugfs-normalize.commands"
    lines: list[str] = []
    for remote_path in sorted(set(remote_paths)):
        for field in ("atime", "ctime", "mtime", "crtime"):
            lines.append(f"set_inode_field {debugfs_quote(remote_path)} {field} @0")
    for field in ("mtime", "wtime", "lastcheck"):
        lines.append(f"set_super_value {field} @0")
    commands.write_text("\n".join(lines) + "\n")
    run(
        ["debugfs", "-w", "-f", str(commands), str(filesystem)],
        capture=True,
        env={**os.environ, "E2FSPROGS_FAKE_TIME": "1"},
    )


def extract_sendspin_binary(archive_path: Path, profile: ReleaseProfile, destination: Path) -> None:
    with tarfile.open(archive_path, "r:gz") as archive:
        members = [member for member in archive.getmembers() if member.isfile()]
        matches = [member for member in members if member.name == profile.sendspin_binary_name]
        if len(matches) != 1:
            raise BuildError(
                f"Sendspin archive must contain exactly one {profile.sendspin_binary_name}; found {len(matches)}"
            )
        stream = archive.extractfile(matches[0])
        assert stream is not None
        payload = stream.read()
    if profile.sendspin_binary_sha256 is not None:
        actual_binary_hash = hashlib.sha256(payload).hexdigest()
        if actual_binary_hash != profile.sendspin_binary_sha256:
            raise BuildError(
                "SHA-256 mismatch for Sendspin player binary: "
                f"expected {profile.sendspin_binary_sha256}, got {actual_binary_hash}"
            )
    if len(payload) < 20 or payload[:4] != b"\x7fELF":
        raise BuildError("Sendspin release payload is not an ELF binary")
    machine = struct.unpack_from("<H", payload, 18)[0]
    if machine != 183:
        raise BuildError(f"Sendspin ELF is not AArch64 (e_machine={machine})")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(payload)
    destination.chmod(0o755)


def build_squashfs(tree: Path, output: Path) -> None:
    output.unlink(missing_ok=True)
    run(
        [
            "mksquashfs",
            str(tree),
            str(output),
            "-noappend",
            "-comp",
            "gzip",
            "-b",
            "16384",
            "-all-root",
            "-no-xattrs",
            "-mkfs-time",
            "0",
            "-all-time",
            "0",
            "-quiet",
        ]
    )


def compress_image(source: Path, output: Path) -> None:
    """Compress an image and atomically replace the final artifact."""

    temporary = Path(f"{output}.part")
    temporary.unlink(missing_ok=True)
    try:
        with source.open("rb") as input_stream, lzma.open(
            temporary, "wb", preset=9 | lzma.PRESET_EXTREME
        ) as compressed:
            shutil.copyfileobj(input_stream, compressed, length=1024 * 1024)
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)


def create_default_config(config_tool: Path, state_dir: Path) -> Path:
    env = os.environ.copy()
    env["SENDSPIN_STATE_DIR"] = str(state_dir)
    # The builder may run on a non-AArch64 host; runtime saves validate with the real player.
    env["SENDSPIN_SKIP_PLAYER_VALIDATION"] = "1"
    result = subprocess.run(
        [
            str(config_tool),
            "set",
            "no",
            "piCorePlayer Sendspin",
            "",
            "",
            "flac",
            "150",
            "0",
            "48000",
            "16",
        ],
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode != 0:
        raise BuildError(f"failed to generate default Sendspin config: {result.stderr}")
    return state_dir / "player.yaml"


def prepare_www_overlay(
    stock_functions: Path,
    stock_diagnostics: Path,
    destination: Path,
) -> None:
    """Stage web replacements for installation after parallel TCZ linking."""

    shutil.copytree(WWW_OVERLAY, destination, symlinks=True)
    staged_root = destination / "usr/local/share/pcp-sendspin"
    staged_root.mkdir(parents=True, exist_ok=True)

    patched_functions = staged_root / "pcp-functions"
    patched_functions.write_text(patch_navigation(stock_functions.read_text()))
    patched_functions.chmod(stock_functions.stat().st_mode & 0o777)

    patched_diagnostics = staged_root / "diag_logs.cgi"
    patched_diagnostics.write_text(
        patch_diagnostics_logs(stock_diagnostics.read_text())
    )
    patched_diagnostics.chmod(stock_diagnostics.stat().st_mode & 0o777)

    installer = destination / "usr/local/tce.installed/pcp-sendspin-www"
    if not installer.is_file() or not installer.stat().st_mode & 0o111:
        raise BuildError("web overlay installer is missing or not executable")
    viewer = destination / "usr/local/bin/pcp-sendspin-log-view"
    if not viewer.is_file() or not viewer.stat().st_mode & 0o111:
        raise BuildError("diagnostics log viewer is missing or not executable")


def build_image(
    profile: ReleaseProfile,
    image_archive: Path,
    sendspin_archive: Path,
    output_dir: Path,
    *,
    keep_uncompressed: bool = False,
) -> dict[str, object]:
    require_commands(("debugfs", "e2fsck", "mksquashfs", "unsquashfs"))
    initial_project_inputs = project_input_provenance(profile)
    initial_toolchain = image_toolchain_provenance()
    output_dir.mkdir(parents=True, exist_ok=True)
    build_root = output_dir.parent / "work"
    build_root.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="pcp-sendspin-", dir=build_root) as temporary:
        work = Path(temporary)
        base_image = work / "base.img"
        print("Decompressing official piCorePlayer image...")
        with lzma.open(image_archive, "rb") as compressed, base_image.open("wb") as output:
            shutil.copyfileobj(compressed, output, length=1024 * 1024)

        original_image_hash = sha256_file(base_image)
        partition = select_linux_partition(base_image)
        filesystem = work / "pcp-root.ext4"
        copy_region(base_image, filesystem, partition.byte_offset, partition.byte_length)

        stock = work / "stock"
        onboot_path = stock / "onboot.lst"
        mydata_path = stock / "mydata.tgz"
        stock_web_tcz = stock / profile.stock_web_extension
        debugfs_dump(filesystem, "/tce/onboot.lst", onboot_path)
        debugfs_dump(filesystem, "/tce/mydata.tgz", mydata_path)
        debugfs_dump(
            filesystem,
            f"/tce/optional/{profile.stock_web_extension}",
            stock_web_tcz,
        )

        onboot_source = onboot_path.read_text()
        patched_onboot = patch_onboot(onboot_source, profile.stock_web_extension)
        patched_onboot_path = work / "generated/onboot.lst"
        patched_onboot_path.parent.mkdir(parents=True, exist_ok=True)
        patched_onboot_path.write_text(patched_onboot)

        patched_mydata = work / "generated/mydata.tgz"
        rewrite_tar_member(
            mydata_path,
            patched_mydata,
            "usr/local/etc/init.d/pcp_startup.sh",
            lambda payload: patch_startup(payload.decode()).encode(),
        )

        runtime_tree = work / "runtime-tree"
        shutil.copytree(RUNTIME_OVERLAY, runtime_tree, symlinks=True)
        sendspin_binary = runtime_tree / "usr/local/bin/sendspin-player"
        extract_sendspin_binary(sendspin_archive, profile, sendspin_binary)
        runtime_tcz = work / "generated/pcp-sendspin.tcz"
        build_squashfs(runtime_tree, runtime_tcz)

        stock_web_tree = work / "stock-web-tree"
        run(["unsquashfs", "-d", str(stock_web_tree), str(stock_web_tcz)], capture=True)
        stock_functions = stock_web_tree / "var/www/cgi-bin/pcp-functions"
        if not stock_functions.is_file():
            raise BuildError("stock web extension does not contain pcp-functions")
        stock_diagnostics = stock_web_tree / "var/www/cgi-bin/diag_logs.cgi"
        if not stock_diagnostics.is_file():
            raise BuildError("stock web extension does not contain diag_logs.cgi")
        www_tree = work / "www-tree"
        prepare_www_overlay(stock_functions, stock_diagnostics, www_tree)
        www_tcz = work / "generated/pcp-sendspin-www.tcz"
        build_squashfs(www_tree, www_tcz)

        generated = work / "generated"
        runtime_dep = generated / "pcp-sendspin.tcz.dep"
        runtime_dep.write_text("pcp-libopus.tcz\nlibasound.tcz\n")
        runtime_md5 = generated / "pcp-sendspin.tcz.md5.txt"
        runtime_md5.write_text(f"{md5_file(runtime_tcz)}  pcp-sendspin.tcz\n")
        www_md5 = generated / "pcp-sendspin-www.tcz.md5.txt"
        www_md5.write_text(f"{md5_file(www_tcz)}  pcp-sendspin-www.tcz\n")
        default_state = generated / "sendspin-state"
        default_config = create_default_config(
            runtime_tree / "usr/local/bin/pcp-sendspin-config", default_state
        )

        print("Injecting Sendspin extensions and persistent configuration...")
        debugfs_mkdir(filesystem, "/tce/sendspin")
        replacements = {
            "/tce/onboot.lst": patched_onboot_path,
            "/tce/mydata.tgz": patched_mydata,
            "/tce/optional/pcp-sendspin.tcz": runtime_tcz,
            "/tce/optional/pcp-sendspin.tcz.dep": runtime_dep,
            "/tce/optional/pcp-sendspin.tcz.md5.txt": runtime_md5,
            "/tce/optional/pcp-sendspin-www.tcz": www_tcz,
            "/tce/optional/pcp-sendspin-www.tcz.md5.txt": www_md5,
            "/tce/sendspin/player.yaml": default_config,
        }
        for remote, local in replacements.items():
            debugfs_replace(filesystem, remote, local)
        normalize_ext4_timestamps(
            filesystem,
            [
                *replacements,
                "/tce",
                "/tce/optional",
                "/tce/sendspin",
            ],
            work,
        )

        check = subprocess.run(
            ["e2fsck", "-fn", str(filesystem)],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        if check.returncode not in (0, 1):
            raise BuildError(
                f"generated ext filesystem failed e2fsck ({check.returncode}):\n{check.stdout}"
            )

        output_base = image_output_base(profile)
        generated_image = work / f"{output_base}.img"
        shutil.copy2(base_image, generated_image)
        splice_region(
            filesystem,
            generated_image,
            partition.byte_offset,
            partition.byte_length,
        )

        print("Verifying generated image contents...")
        verify_filesystem = work / "verify.ext4"
        copy_region(
            generated_image,
            verify_filesystem,
            partition.byte_offset,
            partition.byte_length,
        )
        verified_onboot = work / "verify/onboot.lst"
        verified_mydata = work / "verify/mydata.tgz"
        debugfs_dump(verify_filesystem, "/tce/onboot.lst", verified_onboot)
        debugfs_dump(verify_filesystem, "/tce/mydata.tgz", verified_mydata)
        if verified_onboot.read_text() != patched_onboot:
            raise BuildError("final image onboot.lst differs from generated content")
        with tarfile.open(verified_mydata, "r:gz") as archive:
            startup = archive.extractfile("usr/local/etc/init.d/pcp_startup.sh")
            if startup is None or startup.read().count(b"# pcp-sendspin-start") != 1:
                raise BuildError("final image does not contain exactly one Sendspin startup hook")
        for remote, expected in replacements.items():
            if remote in ("/tce/onboot.lst", "/tce/mydata.tgz"):
                continue
            dumped = work / "verify" / Path(remote).name
            debugfs_dump(verify_filesystem, remote, dumped)
            if sha256_file(dumped) != sha256_file(expected):
                raise BuildError(f"final image verification hash mismatch: {remote}")

        image_hash = sha256_file(generated_image)
        final_xz = output_dir / f"{output_base}.img.xz"
        publication = work / "publication"
        publication.mkdir()
        staged_xz = publication / final_xz.name
        print(f"Compressing {final_xz.name}...")
        compress_image(generated_image, staged_xz)
        xz_hash = sha256_file(staged_xz)

        final_project_inputs = project_input_provenance(profile)
        if final_project_inputs != initial_project_inputs:
            raise BuildError("project rebuild inputs changed during image construction")
        final_toolchain = image_toolchain_provenance()
        if final_toolchain != initial_toolchain:
            raise BuildError("image build toolchain changed during image construction")
        source_bundle_path = output_dir / f"{output_base}.rebuild-source.tar.gz"
        staged_source_bundle = publication / source_bundle_path.name
        write_rebuild_source_bundle(profile, staged_source_bundle)
        source_bundle_hash = sha256_file(staged_source_bundle)
        if source_bundle_hash != initial_project_inputs["rebuild_source_sha256"]:
            raise BuildError("rebuild source bundle differs from frozen project inputs")

        manifest: dict[str, object] = {
            "schema_version": 2,
            "profile": asdict(profile),
            "project_inputs": initial_project_inputs,
            "image_toolchain": initial_toolchain,
            "inputs": {
                "image_archive": {
                    "name": image_archive.name,
                    "sha256": sha256_file(image_archive),
                    "uncompressed_sha256": original_image_hash,
                },
                "sendspin_archive": {
                    "name": sendspin_archive.name,
                    "sha256": sha256_file(sendspin_archive),
                },
            },
            "partition": asdict(partition),
            "extensions": {
                "pcp-sendspin.tcz": sha256_file(runtime_tcz),
                "pcp-sendspin-www.tcz": sha256_file(www_tcz),
            },
            "output": {
                "image_name": generated_image.name,
                "image_sha256": image_hash,
                "compressed_name": final_xz.name,
                "compressed_sha256": xz_hash,
                "rebuild_source_name": source_bundle_path.name,
                "rebuild_source_sha256": source_bundle_hash,
            },
            "hardware_validation": "required",
        }
        manifest_path = output_dir / f"{output_base}.manifest.json"
        staged_manifest = publication / manifest_path.name
        staged_manifest.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        sums_path = output_dir / "SHA256SUMS"
        staged_sums = publication / sums_path.name
        staged_sums.write_text(
            f"{xz_hash}  {final_xz.name}\n"
            f"{sha256_file(staged_manifest)}  {manifest_path.name}\n"
            f"{source_bundle_hash}  {source_bundle_path.name}\n"
        )
        # Remove stale metadata first: an interrupted publication can never leave a
        # checksum file that falsely authenticates a mixed old/new artifact set.
        sums_path.unlink(missing_ok=True)
        manifest_path.unlink(missing_ok=True)
        source_bundle_path.unlink(missing_ok=True)
        staged_xz.replace(final_xz)
        staged_manifest.replace(manifest_path)
        staged_source_bundle.replace(source_bundle_path)
        staged_sums.replace(sums_path)
        if keep_uncompressed:
            staged_image = publication / generated_image.name
            shutil.copy2(generated_image, staged_image)
            staged_image.replace(output_dir / generated_image.name)
        return manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build a checksum-pinned piCorePlayer image with Sendspin and web settings."
    )
    parser.add_argument(
        "--profile",
        choices=sorted(RELEASES),
        default=_DIAGNOSTICS_PROFILE,
    )
    parser.add_argument("--image", type=Path, help="Local official piCorePlayer .img.xz")
    parser.add_argument("--sendspin", type=Path, help="Local official Sendspin ARM64 tarball")
    parser.add_argument("--cache-dir", type=Path, default=PROJECT_ROOT / "build/cache")
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "build/out")
    parser.add_argument("--keep-uncompressed", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    profile = RELEASES[args.profile]
    try:
        if not profile.buildable_with_current_overlays:
            successor = f"; use {profile.superseded_by}" if profile.superseded_by else ""
            raise BuildError(
                f"profile {profile.name} is historical and incompatible with the current overlays"
                f"{successor}"
            )
        verify_release_patch_provenance(profile)
        image_archive = obtain_artifact(
            args.image,
            profile.image_url,
            profile.image_sha256,
            args.cache_dir,
            "piCorePlayer image",
            "--image",
        )
        if args.sendspin is None and profile.sendspin_builder_path is not None:
            sendspin_archive = build_profile_sendspin(profile, args.cache_dir)
        else:
            sendspin_archive = obtain_artifact(
                args.sendspin,
                profile.sendspin_url,
                profile.sendspin_sha256,
                args.cache_dir,
                "Sendspin player",
                "--sendspin",
            )
        manifest = build_image(
            profile,
            image_archive,
            sendspin_archive,
            args.output_dir,
            keep_uncompressed=args.keep_uncompressed,
        )
    except (BuildError, OSError, lzma.LZMAError, tarfile.TarError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    output = manifest["output"]
    assert isinstance(output, dict)
    print(f"Built {output['compressed_name']}")
    print(f"SHA-256: {output['compressed_sha256']}")
    print("Hardware validation is still required before release use.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
