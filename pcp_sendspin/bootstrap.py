"""Deterministic fixed bootstrap and factory-generation image layout."""

import gzip
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import shutil
import stat

from . import update_format as wire
from .update_bundle import verify_update_bundle


UPDATER_DIR = "usr/local/share/pcp-sendspin-updater"
FIXED_FILES = {
    "usr/local/bin/pcp-sendspin-update", "usr/local/bin/pcp-sendspin-log-view",
    "usr/local/tce.installed/pcp-sendspin-bootstrap", "usr/local/tce.installed/pcp-sendspin-www",
    "usr/local/share/pcp-sendspin/pcp-functions", "usr/local/share/pcp-sendspin/diag_logs.cgi",
    "var/www/cgi-bin/sendspin-update.cgi", "var/www/js/pcp-sendspin-update.js",
    "var/www/css/pcp-sendspin-update.css",
} | {UPDATER_DIR + "/" + name for name in (
    "platform_ops.py", "store.py", "controller.py", "web.py", "update_format.py",
    "trust.json", "update-public-key.pem",
)}


def compatibility_record(profile, lock):
    packages = {name: {"name": name, "sha256": digest, "dependencies": []}
                for name, digest in lock["stock_runtime_extensions"].items()}
    for row in lock["runtime_extensions"]:
        packages[row["name"]] = {"name": row["name"], "sha256": row["sha256"],
                                 "dependencies": sorted(row["dependencies"])}
    canonical = json.dumps([packages[name] for name in sorted(packages)], sort_keys=True,
                           separators=(",", ":")).encode()
    return {"pcp_version": profile.pcp_version, "base_image_sha256": profile.image_sha256,
            "architecture": "aarch64", "bootstrap_abi": str(profile.update_bootstrap_abi),
            "runtime_closure_sha256": hashlib.sha256(canonical).hexdigest(),
            "config_schema": "cpp-cli-conf-1",
            "state_schema": "cpp-sdk-" + (profile.state_format_revision or profile.sendspin_library_revision)}


def prepare_bootstrap(stock_functions, stock_diagnostics, destination, compatibility, factory, public_key):
    from .build import PROJECT_ROOT, prepare_shared_web_overlay

    prepare_shared_web_overlay(stock_functions, stock_diagnostics, destination)
    updater = destination / UPDATER_DIR
    updater.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PROJECT_ROOT / "pcp_sendspin/update_format.py", updater / "update_format.py")
    shutil.copyfile(public_key, updater / "update-public-key.pem")
    (updater / "trust.json").write_text(json.dumps({"factory": factory, "compatibility": compatibility},
                                                  sort_keys=True, separators=(",", ":")) + "\n")


def bootstrap_archive(tree):
    paths = sorted(tree.rglob("*"), key=lambda path: path.relative_to(tree).as_posix())
    ancestors = {str(parent) for name in FIXED_FILES for parent in PurePosixPath(name).parents}
    output = io.BytesIO()

    def member(name, mode, data, inode):
        encoded = name.encode("ascii") + b"\x00"
        fields = (inode, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(encoded), 0)
        output.write(b"070701" + b"".join(f"{value:08x}".encode() for value in fields))
        output.write(encoded)
        output.write(b"\x00" * (-output.tell() % 4))
        output.write(data)
        output.write(b"\x00" * (-output.tell() % 4))

    for inode, path in enumerate(paths, 1):
        name = path.relative_to(tree).as_posix()
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode) and name in ancestors:
            # cpio -d creates missing parents. Do not reset shared pCP directory
            # ownership/modes, especially tce.installed's tc:staff access.
            continue
        if not stat.S_ISREG(mode) or name not in FIXED_FILES:
            raise ValueError("Path is not owned by bootstrap: " + name)
        payload = path.read_bytes()
        if b"-----BEGIN PRIVATE KEY-----" in payload:
            raise ValueError("Private signing material in bootstrap")
        member(name, stat.S_IFREG | (0o755 if mode & 0o111 else 0o644), payload, inode)
    member("TRAILER!!!", 0, b"", len(paths) + 1)
    output.write(b"\x00" * (-output.tell() % 512))
    compressed = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=compressed, mode="wb", mtime=0, compresslevel=9) as archive:
        archive.write(output.getvalue())
    return compressed.getvalue()


def stage_factory(bundle, public_key, compatibility, destination):
    verified = verify_update_bundle(bundle, public_key, compatibility)
    generation = verified["generation"]
    root = destination / "tce/sendspin/updates"
    directory = root / "releases" / generation
    directory.mkdir(parents=True)
    (root / "staging").mkdir(mode=0o700)
    optional = destination / "tce/optional"
    optional.mkdir(parents=True)
    with Path(bundle).open("rb") as source:
        raw, signature, fields = wire.read_prefix(source, Path(bundle).stat().st_size)
        (directory / "manifest.txt").write_bytes(raw)
        (directory / "manifest.sig").write_bytes(signature)
        for role, name in (("runtime", "pcp-sendspin.tcz"), ("web", "pcp-sendspin-www.tcz")):
            with (directory / name).open("wb") as output:
                wire.copy_payload(source, output, int(fields[role + "_size"]), fields[role + "_sha256"])
            checksum = hashlib.md5((directory / name).read_bytes(), usedforsecurity=False).hexdigest()
            (directory / (name + ".md5.txt")).write_text(checksum + "  " + name + "\n")
            for suffix in ("", ".md5.txt"):
                (optional / (name + suffix)).symlink_to("../sendspin/updates/boot-selected/" + name + suffix)
        wire.require_eof(source)
    (directory / "verified.json").write_text(json.dumps({
        "schema": 1, "generation": generation, "signature_sha256": wire.sha256(signature),
        "key_sha256": wire.sha256(Path(public_key).read_bytes()),
    }, sort_keys=True) + "\n")
    (root / "selection.json").write_text(json.dumps({"schema": 1, "selected": generation, "previous": None},
                                                   sort_keys=True) + "\n")
    (root / "boot-selected").symlink_to("releases/" + generation)
    for path in (root, root / "releases", directory):
        path.chmod(0o755)
    for path in directory.iterdir():
        path.chmod(0o644 if ".tcz" in path.name else 0o600)
    (root / "selection.json").chmod(0o600)
    return generation
