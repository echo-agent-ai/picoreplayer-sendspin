"""Host-side release ownership checks and Ed25519 bundle publication."""

import hashlib
from pathlib import Path, PurePosixPath
import struct
import subprocess
import tempfile

from . import update_format as wire


LEGACY_RELEASES = {"cpp-cli-v0.3.0-pcp.1-web-updates.1", "cpp-cli-v1.0.1-pcp.1-web-updates.2"}
LEGACY_FILES = {
    "runtime": {
        "usr/local/bin/sendspin-cli",
        "usr/local/bin/pcp-sendspin-config",
        "usr/local/bin/pcp-sendspin-run",
        "usr/local/bin/pcp-sendspin-watchdog",
        "usr/local/bin/pcp-sendspin-alsa-hint",
        "usr/local/etc/init.d/sendspin",
        "usr/local/share/pcp-sendspin/devices.awk",
        "usr/local/share/pcp-sendspin/version",
        "usr/local/share/pcp-sendspin/release",
    },
    "web": {"var/www/cgi-bin/sendspin.cgi", "var/www/js/pcp-sendspin-pairing.js"},
}
OWNED_FILES = {
    "runtime": LEGACY_FILES["runtime"] | {"usr/local/share/pcp-sendspin/online.py"},
    "web": LEGACY_FILES["web"] | {"var/www/cgi-bin/sendspin-online.cgi", "var/www/js/pcp-sendspin-online.js"},
}


def _run(args):
    try:
        return subprocess.run([str(arg) for arg in args], check=True, capture_output=True,
                              timeout=30).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        raise ValueError("Update tool failed: " + str(args[0])) from error


def validate_inventory(payload, role, release=None):
    """Inspect without extracting untrusted paths or executing extension hooks."""
    allowed = (LEGACY_FILES if release in LEGACY_RELEASES else OWNED_FILES)[role]
    directories = {str(parent) for name in allowed for parent in PurePosixPath(name).parents}
    seen = set()
    listing = _run(["unsquashfs", "-lln", "-UTC", payload]).decode("ascii")
    for row in listing.splitlines():
        columns = row.split(None, 5)
        if len(columns) != 6 or not columns[5].startswith("squashfs-root"):
            raise ValueError("Invalid payload inventory")
        mode, owner, _, _, _, name = columns
        if name == "squashfs-root":
            name = "."
        elif name.startswith("squashfs-root/"):
            name = name[len("squashfs-root/"):]
        else:
            raise ValueError("Invalid payload path")
        if name in seen or owner != "0/0":
            raise ValueError("Invalid payload ownership")
        seen.add(name)
        if mode.startswith("d") and name in directories:
            continue
        if not mode.startswith("-") or name not in allowed or any(c in mode for c in "sStT"):
            raise ValueError("Path is not owned by update payload: " + name)
    files = seen - directories
    if files != allowed and not (release is None and files == LEGACY_FILES[role]):
        raise ValueError("Incomplete update payload")


def _hash(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_signature(manifest, signature, public_key):
    _run(["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", public_key,
          "-in", manifest, "-sigfile", signature])


def verify_update_bundle(path, public_key, compatibility):
    path = Path(path)
    with path.open("rb") as stream, tempfile.TemporaryDirectory() as temporary:
        raw, signature, fields = wire.read_prefix(stream, path.stat().st_size)
        wire.check_compatibility(fields, compatibility)
        root = Path(temporary)
        (root / "manifest").write_bytes(raw)
        (root / "signature").write_bytes(signature)
        verify_signature(root / "manifest", root / "signature", public_key)
        for role in ("runtime", "web"):
            wire.copy_payload(stream, None, int(fields[role + "_size"]), fields[role + "_sha256"])
        wire.require_eof(stream)
    return {"generation": wire.sha256(raw), "manifest": fields}


def create_update_manifest(runtime, web, release, compatibility):
    """Return canonical signing bytes for inspected extension payloads; needs no key."""
    runtime, web = Path(runtime), Path(web)
    for role, payload in (("runtime", runtime), ("web", web)):
        if not 0 < payload.stat().st_size < wire.MAX_BUNDLE:
            raise ValueError("Invalid update payload size")
        validate_inventory(payload, role, release)
    player = _run(["unsquashfs", "-cat", runtime, "usr/local/bin/sendspin-cli"])
    fields = dict(compatibility, schema="1", release=release,
                  player_sha256=hashlib.sha256(player).hexdigest(),
                  runtime_size=str(runtime.stat().st_size), runtime_sha256=_hash(runtime),
                  web_size=str(web.stat().st_size), web_sha256=_hash(web))
    raw = wire.encode_manifest(fields)
    wire.check_compatibility(fields, compatibility)
    if 12 + len(raw) + 64 + runtime.stat().st_size + web.stat().st_size > wire.MAX_BUNDLE:
        raise ValueError("Update bundle exceeds size limit")
    return raw


def write_update_bundle(runtime, web, destination, release, compatibility,
                        private_key=None, public_key=None, *, signature=None):
    """Publish with a local private key or a detached signature over the same manifest."""
    if public_key is None or (private_key is None) == (signature is None):
        raise ValueError("Supply the configured public key and exactly one of private_key or signature")
    runtime, web, destination = Path(runtime), Path(web), Path(destination)
    raw = create_update_manifest(runtime, web, release, compatibility)
    fields = wire.decode_manifest(raw)
    configured = _run(["openssl", "pkey", "-pubin", "-in", public_key, "-outform", "DER"])
    # RFC 8410 Ed25519 SubjectPublicKeyInfo, followed by exactly 32 public-key bytes.
    if len(configured) != 44 or not configured.startswith(bytes.fromhex("302a300506032b6570032100")):
        raise ValueError("Configured update key must be Ed25519")
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        root = Path(temporary)
        if private_key is not None:
            derived = _run(["openssl", "pkey", "-in", private_key, "-pubout", "-outform", "DER"])
            if derived != configured:
                raise ValueError("Signing key does not match configured public key")
            (root / "manifest").write_bytes(raw)
            signature_bytes = _run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", private_key,
                                    "-in", root / "manifest"])
        else:
            with Path(signature).open("rb") as source:
                signature_bytes = source.read(65)
        if len(signature_bytes) != 64:
            raise ValueError("Ed25519 signature must be exactly 64 bytes")
        candidate = root / "bundle"
        with candidate.open("wb") as output:
            output.write(wire.MAGIC + struct.pack(">I", len(raw)) + raw + signature_bytes)
            for role, payload in (("runtime", runtime), ("web", web)):
                with payload.open("rb") as source:
                    wire.copy_payload(source, output, int(fields[role + "_size"]), fields[role + "_sha256"])
                    wire.require_eof(source)
        result = verify_update_bundle(candidate, public_key, compatibility)
        # Publication is exclusive: never silently replace a delivered bundle.
        destination.hardlink_to(candidate)
    return result
