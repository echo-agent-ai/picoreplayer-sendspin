"""Small checked base-command boundary for CPython and pCP MicroPython."""

import os
import sys

from update_format import hex_digest


ON_TARGET = sys.implementation.name == "micropython"


def quote(value):
    if not isinstance(value, str) or "\x00" in value or "\n" in value or "\r" in value:
        raise ValueError("Invalid command argument")
    return "'" + value.replace("'", "'\"'\"'") + "'"


def base_command(name, args=()):
    # No caller-supplied executable names: all callers use fixed applets below.
    command = ["/bin/busybox", name] if ON_TARGET else ["/usr/bin/" + name]
    return " ".join(quote(arg) for arg in command + list(args))


def checked(command):
    if os.system(command + " >/dev/null 2>&1") != 0:
        raise ValueError("Updater system operation failed")


def verify_signature(manifest_path, signature_path, public_key_path):
    openssl = "/usr/local/bin/openssl" if ON_TARGET else "/usr/bin/openssl"
    checked(base_command("timeout", ["15", openssl, "pkeyutl", "-verify", "-rawin",
                                    "-pubin", "-inkey", public_key_path,
                                    "-in", manifest_path, "-sigfile", signature_path]))


def sync():
    checked(base_command("sync"))


def random_id():
    return hex_digest(os.urandom(12))


def path_kind(path):
    """Return lstat's type bits without following the final component."""
    if ON_TARGET:
        parent, name = path.rsplit("/", 1)
        try:
            for entry in os.ilistdir(parent or "/"):
                if entry[0] == name:
                    return entry[1] & 0xf000
        except OSError as error:
            if error.args[0] != 2:
                raise
        return 0
    try:
        return os.lstat(path).st_mode & 0xf000
    except FileNotFoundError:
        return 0


def safe_path(path, expected=None, allow_missing=False):
    if not isinstance(path, str) or not path.startswith("/") or path.endswith("/"):
        raise ValueError("Updater paths must be canonical absolute paths")
    parts = path[1:].split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError("Invalid updater path")
    current = ""
    for index, part in enumerate(parts):
        current += "/" + part
        kind = path_kind(current)
        if not kind and allow_missing:
            return 0
        if current in ("/etc/sysconfig/tcedir", "/var/run") and kind == 0xa000:
            kind = os.stat(current)[0] & 0xf000
        wanted = expected if index == len(parts) - 1 else 0x4000
        if kind == 0xa000 or not kind or (wanted is not None and kind != wanted):
            raise ValueError("Unsafe or missing updater path")
    return kind


def private_directory(path):
    kind = safe_path(path, 0x4000, allow_missing=True)
    if kind:
        return
    parent = path.rsplit("/", 1)[0]
    if parent:
        private_directory(parent)
    os.mkdir(path)
    checked(base_command("chmod", ["700", path]))


def read_file(path, maximum):
    safe_path(path, 0x8000)
    size = os.stat(path)[6]
    if size > maximum:
        raise ValueError("Updater metadata exceeds limit")
    with open(path, "rb") as source:
        data = source.read(maximum + 1)
    if len(data) != size:
        raise ValueError("Incomplete updater metadata")
    return data


def write_file(path, data):
    safe_path(path, 0x8000, allow_missing=True)
    with open(path, "wb") as output:
        if output.write(data) != len(data):
            raise OSError("Incomplete updater metadata write")
    checked(base_command("chmod", ["600", path]))


def atomic_file(path, data):
    safe_path(path, 0x8000, allow_missing=True)
    temporary = path + "." + random_id() + ".tmp"
    try:
        write_file(temporary, data)
        sync()
        os.rename(temporary, path)
        sync()
    finally:
        if path_kind(temporary) == 0x8000:
            os.remove(temporary)


def boot_pointer(path, generation):
    safe_path(path.rsplit("/", 1)[0], 0x4000)
    if path_kind(path) not in (0, 0xa000):
        raise ValueError("Invalid boot pointer")
    temporary = path + "." + random_id() + ".tmp"
    try:
        checked(base_command("ln", ["-s", "releases/" + generation, temporary]))
        sync()
        os.rename(temporary, path)
        sync()
    finally:
        if path_kind(temporary) == 0xa000:
            os.remove(temporary)


def process_identity(pid="self"):
    try:
        with open("/proc/" + pid + "/stat") as source:
            raw = source.read(8192)
        return raw.split(" ", 1)[0] + " " + raw[raw.rfind(")") + 2:].split()[19]
    except (OSError, IndexError):
        return ""


class Lock:
    def __init__(self, run_root, early_boot=False):
        self.root = run_root
        self.path = run_root + "/lock"
        self.early = early_boot
        self.identity = process_identity()
        if not self.identity:
            raise ValueError("Cannot identify updater lock owner")

    def __enter__(self):
        private_directory(self.root)
        if path_kind(self.path):
            safe_path(self.path, 0x4000)
            owner = read_file(self.path + "/owner", 128).decode()
            pid = owner.split(" ", 1)[0]
            if not self.early or not pid.isdigit() or process_identity(pid) == owner:
                raise ValueError("Another update operation is running")
            # Early boot alone repairs an identified obsolete owner; never rm -r.
            os.remove(self.path + "/owner")
            os.rmdir(self.path)
        try:
            os.mkdir(self.path)
        except OSError:
            raise ValueError("Another update operation is running")
        checked(base_command("chmod", ["700", self.path]))
        try:
            write_file(self.path + "/owner", self.identity.encode())
        except BaseException:
            if path_kind(self.path + "/owner") == 0x8000:
                os.remove(self.path + "/owner")
            os.rmdir(self.path)
            raise
        return self

    def __exit__(self, *unused):
        if read_file(self.path + "/owner", 128).decode() == self.identity:
            os.remove(self.path + "/owner")
            os.rmdir(self.path)
