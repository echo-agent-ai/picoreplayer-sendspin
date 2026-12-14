"""Transactional release storage; never reads or writes player-owned state."""

import json
import os

import platform_ops as fs
import update_format as wire


MEMBERS = ("manifest.txt", "manifest.sig", "verified.json", "pcp-sendspin.tcz", "pcp-sendspin-www.tcz",
           "pcp-sendspin.tcz.md5.txt", "pcp-sendspin-www.tcz.md5.txt")
PAYLOADS = (("runtime", "pcp-sendspin.tcz"), ("web", "pcp-sendspin-www.tcz"))
RESERVE = 4 * 1024 * 1024


def load_json(path):
    value = json.loads(fs.read_file(path, 8192).decode())
    if not isinstance(value, dict):
        raise ValueError("Invalid updater record")
    return value


def atomic_json(path, value):
    fs.atomic_file(path, (json.dumps(value) + "\n").encode())


def owned_random(name):
    return len(name) == 24 and all(c in wire.HEX_CHARS for c in name)


class Store:
    def __init__(self, state_root, run_root, trust_root):
        self.root = state_root + "/updates"
        self.run = run_root
        self.trust = trust_root
        config = load_json(trust_root + "/trust.json")
        self.factory = config["factory"]
        if not wire.is_digest(self.factory):
            raise ValueError("Invalid factory generation")
        self.compatibility = config["compatibility"]
        self.public_key = trust_root + "/update-public-key.pem"
        self.key_hash = wire.sha256(fs.read_file(self.public_key, 1024))

    def _prepare(self):
        for path in (self.root, self.root + "/releases", self.root + "/staging"):
            fs.private_directory(path)
        # tce-bootload checks TCZ readability as tc before sudo performs mounts.
        fs.checked(fs.base_command("chmod", ["755", self.root, self.root + "/releases"]))

    def _release(self, generation):
        if not wire.is_digest(generation):
            raise ValueError("Invalid generation ID")
        return self.root + "/releases/" + generation

    def _selection(self):
        fallback = {"schema": 1, "selected": self.factory, "previous": None}
        try:
            value = load_json(self.root + "/selection.json")
            if (len(value) != 3 or any(key not in value for key in ("schema", "selected", "previous"))
                    or value.get("schema") != 1
                    or not wire.is_digest(value.get("selected"))
                    or (value.get("previous") is not None and not wire.is_digest(value["previous"]))):
                raise ValueError("Invalid selection")
            return value, ""
        except (OSError, ValueError):
            return fallback, "Selection record unavailable; factory recovery selected"

    def _boot(self):
        if not fs.path_kind(self.run + "/boot.json"):
            return {"running": None, "recovery": "", "error": "No current-boot selection"}
        value = load_json(self.run + "/boot.json")
        if value.get("running") is not None and not wire.is_digest(value["running"]):
            raise ValueError("Invalid current-boot record")
        return value

    def _candidate(self):
        if not fs.path_kind(self.run + "/candidate.json"):
            return None
        value = load_json(self.run + "/candidate.json").get("generation")
        if not wire.is_digest(value):
            raise ValueError("Invalid candidate record")
        return value

    def _validate(self, generation, signature=False):
        directory = self._release(generation)
        fs.safe_path(directory, 0x4000)
        raw = fs.read_file(directory + "/manifest.txt", wire.MAX_MANIFEST)
        fields = wire.decode_manifest(raw)
        if wire.sha256(raw) != generation:
            raise ValueError("Stored manifest checksum mismatch")
        wire.check_compatibility(fields, self.compatibility)
        sig = fs.read_file(directory + "/manifest.sig", 64)
        receipt = {"schema": 1, "generation": generation,
                   "key_sha256": self.key_hash, "signature_sha256": wire.sha256(sig)}
        if len(sig) != 64 or load_json(directory + "/verified.json") != receipt:
            raise ValueError("Stored generation has no matching verification receipt")
        if signature:
            fs.verify_signature(directory + "/manifest.txt", directory + "/manifest.sig", self.public_key)
        for role, name in PAYLOADS:
            path = directory + "/" + name
            fs.safe_path(path, 0x8000)
            if os.stat(path)[6] != int(fields[role + "_size"]):
                raise ValueError("Stored payload size mismatch")
            with open(path, "rb") as source:
                wire.copy_payload(source, None, int(fields[role + "_size"]), fields[role + "_sha256"])
                wire.require_eof(source)
        return fields

    def inspect(self):
        selection, selection_error = self._selection()
        boot = self._boot()
        candidate = self._candidate()
        pending = selection["selected"] != boot["running"]
        if boot["running"] is None:
            # Recovery with no loadable payload must still accept a new signed
            # upload. It becomes reboot-ready only after a valid selection.
            try:
                self._validate(selection["selected"])
            except (ValueError, OSError):
                pending = False
        result = {"running": boot["running"], "selected": selection["selected"],
                  "previous": selection["previous"], "factory": self.factory, "candidate": candidate,
                  "pending_reboot": pending,
                  "recovery": boot.get("recovery", ""), "error": selection_error or boot.get("error", ""),
                  "reboot_requested": bool(fs.path_kind(self.run + "/reboot-requested")),
                  "releases": {}}
        for generation in (result[key] for key in ("running", "selected", "previous", "factory", "candidate")):
            if not generation or generation in result["releases"]:
                continue
            try:
                fields = wire.decode_manifest(fs.read_file(self._release(generation) + "/manifest.txt", wire.MAX_MANIFEST))
                result["releases"][generation] = {"release": fields["release"], "pcp_version": fields["pcp_version"]}
            except (ValueError, OSError):
                result["releases"][generation] = {"release": "Unavailable", "pcp_version": ""}
        return result

    def _no_pending(self):
        self._writable()
        status = self.inspect()
        if status["pending_reboot"]:
            raise ValueError("An update is pending; reboot or cancel it first")
        return status

    def _writable(self):
        if fs.path_kind(self.run + "/reboot-requested"):
            raise ValueError("Reboot is already scheduled; refresh after the device restarts")

    def _remove_directory(self, directory):
        fs.safe_path(directory, 0x4000)
        names = os.listdir(directory)
        for name in names:
            if name not in MEMBERS:
                raise ValueError("Unexpected file in updater-owned directory")
            fs.safe_path(directory + "/" + name, 0x8000)
        for name in names:
            os.remove(directory + "/" + name)
        os.rmdir(directory)

    def _cleanup(self):
        selection, _ = self._selection()
        keep = (self.factory, self._boot()["running"], selection["selected"],
                selection["previous"], self._candidate())
        for name in os.listdir(self.root + "/staging"):
            if owned_random(name):
                self._remove_directory(self.root + "/staging/" + name)
        for name in os.listdir(self.root + "/releases"):
            if wire.is_digest(name) and name not in keep:
                self._remove_directory(self._release(name))
        for name in os.listdir(self.root):
            for prefix, kind in (("selection.json.", 0x8000), ("boot-selected.", 0xa000)):
                if name.startswith(prefix) and name.endswith(".tmp") and owned_random(name[len(prefix):-4]):
                    path = self.root + "/" + name
                    if fs.path_kind(path) != kind:
                        raise ValueError("Invalid abandoned updater file")
                    os.remove(path)

    def receive(self, stream, length):
        with fs.Lock(self.run):
            self._prepare()
            self._no_pending()
            self._cleanup()
            stage = self.root + "/staging/" + fs.random_id()
            fs.private_directory(stage)
            try:
                raw, signature, fields = wire.read_prefix(stream, length)
                wire.check_compatibility(fields, self.compatibility)
                fs.write_file(stage + "/manifest.txt", raw)
                fs.write_file(stage + "/manifest.sig", signature)
                fs.verify_signature(stage + "/manifest.txt", stage + "/manifest.sig", self.public_key)
                free = os.statvfs(self.root)
                if free[4] * free[1] < int(fields["runtime_size"]) + int(fields["web_size"]) + RESERVE:
                    raise ValueError("Not enough free space; retained releases were preserved")
                for role, name in PAYLOADS:
                    path = stage + "/" + name
                    with open(path, "wb") as output:
                        wire.copy_payload(stream, output, int(fields[role + "_size"]), fields[role + "_sha256"])
                    fs.checked(fs.base_command("chmod", ["600", path]))
                wire.require_eof(stream)
                generation = wire.sha256(raw)
                receipt = {"schema": 1, "generation": generation, "key_sha256": self.key_hash,
                           "signature_sha256": wire.sha256(signature)}
                fs.write_file(stage + "/verified.json", json.dumps(receipt).encode())
                fs.checked(fs.base_command("chmod", ["755", stage]))
                for _, name in PAYLOADS:
                    fs.checked(fs.base_command("chmod", ["644", stage + "/" + name]))
                    # pCP's optional checksum links follow the same generation.
                    # These legacy MD5 files are informational; SHA256 plus the
                    # authenticated manifest is the update integrity boundary.
                    fs.checked("(cd " + fs.quote(stage) + " && " + fs.base_command("md5sum", [name])
                               + " > " + fs.quote(name + ".md5.txt") + ")")
                    fs.checked(fs.base_command("chmod", ["644", stage + "/" + name + ".md5.txt"]))
                fs.sync()
                destination = self._release(generation)
                if fs.path_kind(destination):
                    self._validate(generation, signature=True)
                else:
                    os.rename(stage, destination)
                    fs.sync()
                atomic_json(self.run + "/candidate.json", {"generation": generation})
                if fs.path_kind(stage):
                    self._remove_directory(stage)
                self._cleanup()
                return generation
            finally:
                if fs.path_kind(stage) == 0x4000:
                    self._remove_directory(stage)

    def _select(self, generation, previous):
        self._validate(generation, signature=True)
        atomic_json(self.root + "/selection.json", {"schema": 1, "selected": generation, "previous": previous})
        return self.inspect()

    def install(self, generation):
        with fs.Lock(self.run):
            self._writable()
            self._prepare()
            status = self.inspect()
            if status["pending_reboot"]:
                if generation == status["selected"]:
                    self._validate(generation, signature=True)
                    return status
                raise ValueError("A different update is pending; reboot or cancel it first")
            if generation != status["candidate"]:
                raise ValueError("Upload and verify this candidate before installing")
            if generation == status["running"]:
                return status
            return self._select(generation, status["running"])

    def rollback(self):
        with fs.Lock(self.run):
            status = self._no_pending()
            if not status["previous"]:
                raise ValueError("No previous release is available")
            return self._select(status["previous"], status["running"])

    def cancel_pending(self):
        with fs.Lock(self.run):
            self._writable()
            status = self.inspect()
            if not status["running"]:
                raise ValueError("No running release; use factory recovery")
            if not status["pending_reboot"]:
                return status
            # Keep the pre-install rollback when cancelling; install stored the
            # running generation as previous, so recover it from this boot.
            previous = self._boot().get("previous")
            return self._select(status["running"], previous)

    def recover_factory(self):
        with fs.Lock(self.run):
            self._writable()
            status = self.inspect()
            previous = status["running"] if status["running"] != self.factory else self._boot().get("previous")
            return self._select(self.factory, previous)

    def boot_select(self):
        with fs.Lock(self.run, early_boot=True):
            self._prepare()
            # Calling the hook twice must never retarget mounted extensions.
            if fs.path_kind(self.run + "/boot.json"):
                return self.inspect()
            selection, recovery = self._selection()
            chosen = None
            for generation in (selection["selected"], selection["previous"], self.factory):
                if not generation:
                    continue
                try:
                    self._validate(generation)
                    chosen = generation
                    break
                except (ValueError, OSError):
                    recovery = "Selected release unavailable; booted a verified recovery release"
            if chosen is None:
                # Do not leave a previous boot's invalid pointer loadable.
                if fs.path_kind(self.root + "/boot-selected") == 0xa000:
                    os.remove(self.root + "/boot-selected")
                    fs.sync()
                atomic_json(self.run + "/boot.json", {"running": None, "previous": None,
                            "recovery": recovery, "error": "No valid release; use the recovery page"})
                return self.inspect()
            if recovery or chosen != selection["selected"]:
                selection = {"schema": 1, "selected": chosen, "previous": None}
                atomic_json(self.root + "/selection.json", selection)
            fs.boot_pointer(self.root + "/boot-selected", chosen)
            atomic_json(self.run + "/boot.json", {"running": chosen, "previous": selection["previous"],
                        "recovery": recovery, "error": ""})
            self._cleanup()
            return self.inspect()
