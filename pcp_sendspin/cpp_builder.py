"""Build the pinned ARM64 C++ player with disconnected CMake dependency resolution."""

from __future__ import annotations

import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parents[1]
LOCK = Path(__file__).with_name("cpp_inputs.json")
BINARY = "sendspin-cli-linux-arm64"


def sha256(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def load_inputs() -> dict:
    inputs = json.loads(LOCK.read_text())
    for patch in inputs["patches"]:
        if sha256(ROOT / patch["path"]) != patch["sha256"]:
            raise RuntimeError(f"patch checksum mismatch: {patch['path']}")
    return inputs


def obtain(row: dict, cache: Path) -> Path:
    suffix = ".deb" if row["kind"] == "deb" else ".tar.gz"
    path = cache / (row["sha256"] + suffix)
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=cache, prefix="download-", delete=False) as file:
            temporary = Path(file.name)
        try:
            subprocess.run(["curl", "--fail", "--location", "--silent", "--show-error",
                            "--max-time", "180", "--output", str(temporary), row["url"]], check=True)
            if sha256(temporary) != row["sha256"]:
                raise RuntimeError(f"download checksum mismatch: {row['name']}")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    if sha256(path) != row["sha256"]:
        raise RuntimeError(f"cached checksum mismatch: {row['name']}")
    return path


def unpack(archive: Path, destination: Path) -> Path:
    destination.mkdir()
    with tarfile.open(archive) as source:
        source.extractall(destination, filter="data")
    entries = list(destination.iterdir())
    if len(entries) != 1 or not entries[0].is_dir():
        raise RuntimeError(f"expected one source root in {archive}")
    return entries[0]


def normalized_archive(binary: Path, destination: Path) -> None:
    with destination.open("xb") as output:
        with gzip.GzipFile(filename="", fileobj=output, mode="wb", mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w", format=tarfile.USTAR_FORMAT) as tar:
                info = tarfile.TarInfo(BINARY)
                info.size = binary.stat().st_size
                info.mode = 0o755
                info.uid = info.gid = info.mtime = 0
                with binary.open("rb") as data:
                    tar.addfile(info, data)


def apply_exact_patch(source: Path, patch: Path) -> None:
    result = subprocess.run(
        ["patch", "--batch", "--forward", "--fuzz=0", "-p1", "-i", str(patch)],
        cwd=source, env={**os.environ, "LC_ALL": "C"}, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True,
    )
    if result.returncode or re.search(r"\((?:offset |.*fuzz )", result.stdout):
        raise RuntimeError(f"patch did not apply exactly: {patch.name}\n{result.stdout}")


def build(version: str, output: Path, inputs: dict) -> None:
    if version != inputs["appliance_version"]:
        raise RuntimeError(f"this source pin builds only {inputs['appliance_version']}")
    if not output.is_absolute():
        raise RuntimeError("output directory must be absolute")
    binary = output / BINARY
    archive = output / f"{BINARY}-{version}.tar.gz"
    if binary.exists() or archive.exists():
        raise RuntimeError("refusing to overwrite existing player artifacts")
    output.mkdir(parents=True, exist_ok=True)
    cache = Path(os.environ.get("PCP_CPP_CACHE", ROOT / "build/cache/cpp-pinned"))
    cache.mkdir(parents=True, exist_ok=True)
    downloads = {row["name"]: obtain(row, cache) for row in inputs["inputs"]}

    with tempfile.TemporaryDirectory(prefix="cpp-build-", dir=output) as temporary:
        private = Path(temporary)
        work = private / "work"
        work.mkdir()
        sources = {}
        # Never expose these checked packages through the writable source mount.
        sysroot = private / "sysroot"
        sysroot.mkdir()
        (work / "sysroot").mkdir()
        for row in inputs["inputs"]:
            name = row["name"]
            if row["kind"] == "deb":
                subprocess.run(["dpkg-deb", "-x", str(downloads[name]), str(sysroot)], check=True)
            else:
                sources[name] = unpack(downloads[name], work / name)
        for name, relative, source in (
            ("micro_flac", "lib/micro-ogg-demuxer", "flac_ogg"),
            ("micro_opus", "lib/micro-ogg-demuxer", "ogg"),
            ("micro_opus", "lib/opus", "opus"),
        ):
            shutil.copytree(sources[source], sources[name] / relative, dirs_exist_ok=True)
        for patch in inputs["patches"]:
            apply_exact_patch(sources[patch["source"]], ROOT / patch["path"])

        def mounted(path: Path) -> str:
            return "/work/" + str(path.relative_to(work))

        libraries = ["/work/sysroot/usr/lib/aarch64-linux-gnu", "/work/sysroot/lib/aarch64-linux-gnu"]
        sandbox = ["docker", "run", "--rm", "--network", "none", "--pull", "never",
                   "--user", f"{os.getuid()}:{os.getgid()}"]
        docker = [*sandbox,
                  "-e", "SOURCE_DATE_EPOCH=0", "-e", "TZ=UTC", "-e", "LC_ALL=C",
                  "-e", "LD_LIBRARY_PATH=" + ":".join(libraries),
                  "-v", f"{work}:/work", "-v", f"{sysroot}:/work/sysroot:ro",
                  "-w", "/work", inputs["builder_image"]]
        cmake = mounted(sources["cmake"] / "bin/cmake")
        configure = [cmake, "-S", mounted(sources["cli"]), "-B", "/work/compiled",
                     "-DCMAKE_BUILD_TYPE=Release", "-DFETCHCONTENT_FULLY_DISCONNECTED=ON",
                     "-DSENDSPIN_CLI_BUILD_TESTS=OFF", "-DSENDSPIN_BUILD_TESTS=OFF",
                     "-DSENDSPIN_CLI_WITH_TUI=OFF",
                     "-DBUILD_EXAMPLES=OFF", "-DSENDSPIN_CLI_WITH_ALSA=ON",
                     "-DSENDSPIN_CLI_WITH_MDNS=ON", "-DSENDSPIN_CLI_WITH_PORTAUDIO=OFF",
                     "-DSENDSPIN_CLI_WITH_PULSE=OFF", "-DSENDSPIN_CLI_WITH_PIPEWIRE=OFF",
                     "-DPATCH_EXECUTABLE=/work/sysroot/usr/bin/patch",
                     "-DCMAKE_SKIP_RPATH=ON", "-DCMAKE_C_FLAGS=-ffile-prefix-map=/work=.",
                     "-DCMAKE_CXX_FLAGS=-ffile-prefix-map=/work=.",
                     "-DCMAKE_EXE_LINKER_FLAGS=-static-libstdc++ -static-libgcc " +
                     " ".join("-Wl,-rpath-link," + path for path in libraries),
                     "-DALSA_INCLUDE_DIR=/work/sysroot/usr/include",
                     "-DALSA_LIBRARY=/work/sysroot/usr/lib/aarch64-linux-gnu/libasound.so",
                     "-DSENDSPIN_CLI_DNS_SD_INCLUDE_DIR=/work/sysroot/usr/include/avahi-compat-libdns_sd",
                     "-DSENDSPIN_CLI_DNS_SD_LIBRARY=/work/sysroot/usr/lib/aarch64-linux-gnu/libdns_sd.so",
                     "-DFETCHCONTENT_SOURCE_DIR_SENDSPIN=" + mounted(sources["sdk"])]
        for name in ("arduinojson", "micro_flac", "micro_opus", "ixwebsocket", "noise_c"):
            configure.append("-DFETCHCONTENT_SOURCE_DIR_" + name.upper() + "=" + mounted(sources[name]))
        configured = subprocess.run(docker + configure, capture_output=True, text=True)
        (output / "configure.log").write_text(configured.stdout + configured.stderr)
        configured.check_returncode()
        if "audio backends: null, stdout, alsa" not in configured.stdout or "mDNS: dns_sd" not in configured.stdout:
            raise RuntimeError("required ALSA or DNS-SD backend was omitted")
        with (output / "compile.log").open("w") as log:
            subprocess.run(docker + [cmake, "--build", "/work/compiled", "--parallel", "2",
                                    "--target", "sendspin-cli"], stdout=log, stderr=log, check=True)
        subprocess.run(docker + ["strip", "/work/compiled/sendspin-cli"], check=True)
        executable = work / "compiled/sendspin-cli"
        if executable.resolve(strict=True) != executable or not executable.is_file():
            raise RuntimeError("builder output must be a regular file, not a link")
        # The final writer has exited. Freeze the bytes outside /work before
        # validation; neither the inspector nor the player can modify the copy.
        frozen = private / "player"
        shutil.copyfile(executable, frozen)
        frozen.chmod(0o555)
        readonly = [*sandbox, "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                    "-v", f"{frozen}:/player:ro"]
        elf = subprocess.check_output([*readonly, inputs["builder_image"], "/usr/bin/readelf",
                                       "-h", "-d", "-V", "/player"], text=True)
        if "AArch64" not in elf or "libstdc++.so" in elf or "(RUNPATH)" in elf or "(RPATH)" in elf:
            raise RuntimeError("unexpected ELF architecture or dynamic runtime search path")
        (output / "elf.txt").write_text(elf)
        built_version = subprocess.check_output(
            [*readonly, "-v", f"{sysroot}:/runtime:ro",
             "-e", "LD_LIBRARY_PATH=/runtime/usr/lib/aarch64-linux-gnu:/runtime/lib/aarch64-linux-gnu",
             inputs["builder_image"], "/player", "--version"], text=True,
        )
        expected = f"sendspin-cli {version.removeprefix('v')}+{inputs['cli_revision'][:8]}"
        if built_version.splitlines() != [expected, f"sendspin-cpp {inputs['sdk_tag']}"]:
            raise RuntimeError("built player version does not match source pins")
        packed = private / archive.name
        normalized_archive(frozen, packed)
        frozen.rename(binary)
        binary.chmod(0o755)
        packed.rename(archive)

    (output / "player-build.json").write_text(json.dumps({
        "inputs": inputs, "requested_version": version, "reported_version": built_version.strip(),
        "binary_sha256": sha256(binary), "archive_sha256": sha256(archive),
        "input_lock_sha256": sha256(LOCK), "builder_sha256": sha256(Path(__file__)),
        "production_tests": "off; focused development checks recorded separately",
    }, indent=2) + "\n")
    print(f"{sha256(binary)}  {binary}\n{sha256(archive)}  {archive}")


def main() -> None:
    inputs = load_inputs()
    if sys.argv[1:] == ["--print-inputs"]:
        print(json.dumps(inputs, indent=2))
        return
    if len(sys.argv) != 3:
        raise RuntimeError("usage: cpp_builder.py VERSION ABSOLUTE_OUTPUT_DIR")
    build(sys.argv[1], Path(sys.argv[2]), inputs)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
