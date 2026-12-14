"""Bounded signed-update framing shared verbatim with target MicroPython."""

import binascii
import hashlib
import struct


MAGIC = b"PCPSSU1\n"
MAX_MANIFEST = 4096
MAX_BUNDLE = 64 * 1024 * 1024
CHUNK = 64 * 1024
KEYS = (
    "schema", "release", "pcp_version", "base_image_sha256", "architecture",
    "bootstrap_abi", "runtime_closure_sha256", "config_schema", "state_schema",
    "player_sha256", "runtime_size", "runtime_sha256", "web_size", "web_sha256",
)
COMPATIBILITY_KEYS = KEYS[2:9]
LABEL_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-_+"
HEX_CHARS = "0123456789abcdef"


def hex_digest(digest):
    return binascii.hexlify(digest).decode()


def sha256(data):
    return hex_digest(hashlib.sha256(data).digest())


def is_digest(value):
    return isinstance(value, str) and len(value) == 64 and all(c in HEX_CHARS for c in value)


def decimal(value, maximum):
    if not value or len(value) > 10 or value[0] == "0" or any(c not in "0123456789" for c in value):
        raise ValueError("Noncanonical positive decimal")
    result = int(value)
    if result > maximum:
        raise ValueError("Size exceeds supported limit")
    return result


def decode_manifest(raw):
    if not raw or len(raw) > MAX_MANIFEST or any(c > 127 for c in raw):
        raise ValueError("Invalid manifest encoding or size")
    lines = raw.decode().split("\n")
    if len(lines) != len(KEYS) + 1 or lines[-1] != "":
        raise ValueError("Invalid manifest fields")
    fields = {}
    for key, line in zip(KEYS, lines):
        prefix = key + "="
        if not line.startswith(prefix):
            raise ValueError("Invalid manifest order or field")
        value = line[len(prefix):]
        if key.endswith("_sha256"):
            if not is_digest(value):
                raise ValueError("Invalid manifest digest")
        elif key.endswith("_size"):
            decimal(value, MAX_BUNDLE)
        elif not value or len(value) > 96 or any(c not in LABEL_CHARS for c in value):
            raise ValueError("Invalid manifest label")
        fields[key] = value
    if fields["schema"] != "1":
        raise ValueError("Unsupported bundle schema")
    decimal(fields["bootstrap_abi"], 999)
    return fields


def encode_manifest(fields):
    if len(fields) != len(KEYS) or any(key not in fields for key in KEYS):
        raise ValueError("Invalid manifest fields")
    raw = "".join(key + "=" + str(fields[key]) + "\n" for key in KEYS).encode()
    decode_manifest(raw)
    return raw


def check_compatibility(fields, expected):
    if len(expected) != len(COMPATIBILITY_KEYS):
        raise ValueError("Invalid bootstrap compatibility record")
    for key in COMPATIBILITY_KEYS:
        if key not in expected or fields[key] != expected[key]:
            raise ValueError("Incompatible update: " + key)


def read_exact(stream, length):
    parts = []
    remaining = length
    while remaining:
        part = stream.read(min(remaining, CHUNK))
        if not part or len(part) > remaining:
            raise ValueError("Incomplete update upload")
        parts.append(part)
        remaining -= len(part)
    return b"".join(parts)


def read_prefix(stream, total):
    if not isinstance(total, int) or total < 77 or total > MAX_BUNDLE:
        raise ValueError("Invalid update length")
    if read_exact(stream, 8) != MAGIC:
        raise ValueError("Not a supported Sendspin update")
    size = struct.unpack(">I", read_exact(stream, 4))[0]
    if not 1 <= size <= MAX_MANIFEST:
        raise ValueError("Invalid manifest length")
    raw = read_exact(stream, size)
    fields = decode_manifest(raw)
    expected = 12 + size + 64 + int(fields["runtime_size"]) + int(fields["web_size"])
    if expected != total:
        raise ValueError("Update length does not match manifest")
    return raw, read_exact(stream, 64), fields


def copy_payload(stream, output, size, expected_hash):
    digest = hashlib.sha256()
    remaining = size
    while remaining:
        chunk = read_exact(stream, min(remaining, CHUNK))
        if output is not None:
            written = output.write(chunk)
            if written != len(chunk):
                raise OSError("Incomplete payload write")
        digest.update(chunk)
        remaining -= len(chunk)
    if hex_digest(digest.digest()) != expected_hash:
        raise ValueError("Update payload checksum mismatch")


def require_eof(stream):
    if stream.read(1):
        raise ValueError("Unexpected trailing update bytes")
