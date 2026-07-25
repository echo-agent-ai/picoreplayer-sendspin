"""Reproducible no-root image builder for piCorePlayer + Sendspin."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import gzip
import hashlib
import io
import json
import lzma
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
from typing import Callable
from urllib.request import Request, urlopen

from .patching import MbrPartition, parse_mbr_partitions, patch_navigation, patch_startup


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
    sendspin_url: str
    sendspin_sha256: str
    sendspin_binary_name: str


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
    )
}

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_OVERLAY = PROJECT_ROOT / "overlay/runtime"
WWW_OVERLAY = PROJECT_ROOT / "overlay/www"
CUSTOM_EXTENSIONS = ("pcp-sendspin.tcz", "pcp-sendspin-www.tcz")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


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
    url: str,
    expected_hash: str,
    cache_dir: Path,
    label: str,
) -> Path:
    if provided is not None:
        artifact = provided.resolve()
    else:
        filename = url.rsplit("/", 1)[-1]
        artifact = cache_dir / filename
        if not artifact.exists():
            print(f"Downloading {label}: {url}")
            download(url, artifact)
    if not artifact.is_file():
        raise BuildError(f"{label} not found: {artifact}")
    verify_sha256(artifact, expected_hash, label)
    return artifact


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


def prepare_www_overlay(stock_functions: Path, destination: Path) -> None:
    """Build a web overlay whose navigation replacement is installed after TCZ loading."""

    shutil.copytree(WWW_OVERLAY, destination)
    patched_functions = destination / "usr/local/share/pcp-sendspin/pcp-functions"
    patched_functions.parent.mkdir(parents=True, exist_ok=True)
    patched_functions.write_text(patch_navigation(stock_functions.read_text()))
    patched_functions.chmod(stock_functions.stat().st_mode & 0o777)
    installer = destination / "usr/local/tce.installed/pcp-sendspin-www"
    if not installer.is_file() or not installer.stat().st_mode & 0o111:
        raise BuildError("web overlay navigation installer is missing or not executable")


def build_image(
    profile: ReleaseProfile,
    image_archive: Path,
    sendspin_archive: Path,
    output_dir: Path,
    *,
    keep_uncompressed: bool = False,
) -> dict[str, object]:
    require_commands(("debugfs", "e2fsck", "mksquashfs", "unsquashfs"))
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
        shutil.copytree(RUNTIME_OVERLAY, runtime_tree)
        sendspin_binary = runtime_tree / "usr/local/bin/sendspin-player"
        extract_sendspin_binary(sendspin_archive, profile, sendspin_binary)
        runtime_tcz = work / "generated/pcp-sendspin.tcz"
        build_squashfs(runtime_tree, runtime_tcz)

        stock_web_tree = work / "stock-web-tree"
        run(["unsquashfs", "-d", str(stock_web_tree), str(stock_web_tcz)], capture=True)
        stock_functions = stock_web_tree / "var/www/cgi-bin/pcp-functions"
        if not stock_functions.is_file():
            raise BuildError("stock web extension does not contain pcp-functions")
        www_tree = work / "www-tree"
        prepare_www_overlay(stock_functions, www_tree)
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

        output_base = f"piCorePlayer{profile.pcp_version}-sendspin-{profile.sendspin_version}-arm64"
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

        manifest: dict[str, object] = {
            "schema_version": 1,
            "profile": asdict(profile),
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
            },
            "hardware_validation": "required",
        }
        manifest_path = output_dir / f"{output_base}.manifest.json"
        staged_manifest = publication / manifest_path.name
        staged_manifest.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        sums_path = output_dir / "SHA256SUMS"
        staged_sums = publication / sums_path.name
        staged_sums.write_text(
            f"{xz_hash}  {final_xz.name}\n{sha256_file(staged_manifest)}  {manifest_path.name}\n"
        )
        # Remove stale metadata first: an interrupted publication can never leave a
        # checksum file that falsely authenticates a mixed old/new artifact set.
        sums_path.unlink(missing_ok=True)
        manifest_path.unlink(missing_ok=True)
        staged_xz.replace(final_xz)
        staged_manifest.replace(manifest_path)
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
        default="pcp-11.1.0-sendspin-0.1.1",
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
        image_archive = obtain_artifact(
            args.image,
            profile.image_url,
            profile.image_sha256,
            args.cache_dir,
            "piCorePlayer image",
        )
        sendspin_archive = obtain_artifact(
            args.sendspin,
            profile.sendspin_url,
            profile.sendspin_sha256,
            args.cache_dir,
            "Sendspin player",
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
