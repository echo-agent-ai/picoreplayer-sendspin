"""Real, disposable signing keys and squashfs payloads for updater checks."""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
UPDATER = ROOT / "overlay/bootstrap/usr/local/share/pcp-sendspin-updater"
COMPATIBILITY = {
    "pcp_version": "11.1.0",
    "base_image_sha256": "89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9",
    "architecture": "aarch64",
    "bootstrap_abi": "1",
    "runtime_closure_sha256": hashlib.sha256(b"test runtime closure\n").hexdigest(),
    "config_schema": "cpp-cli-conf-1",
    "state_schema": "cpp-sdk-1d9ef34a97e5422ce634b162910e60001d213ced",
}


def command(args):
    return subprocess.run([str(a) for a in args], check=True, capture_output=True,
                          timeout=30).stdout


def make_keypair(root):
    root.mkdir(parents=True, exist_ok=True)
    private, public = root / "test-private.pem", root / "test-public.pem"
    command(["openssl", "genpkey", "-algorithm", "ED25519", "-out", private])
    private.chmod(0o600)
    command(["openssl", "pkey", "-in", private, "-pubout", "-out", public])
    return private, public


def make_tcz(root, role, label, extra=None, *, online=True):
    tree = root / (role + "-tree")
    name = "usr/local/bin/sendspin-cli" if role == "runtime" else "var/www/cgi-bin/sendspin.cgi"
    member = tree / name
    member.parent.mkdir(parents=True, exist_ok=True)
    member.write_text("#!/bin/sh\nprintf '%s\\n' '" + label + "'\n")
    member.chmod(0o755)
    if role == "runtime":
        files = ["usr/local/bin/pcp-sendspin-" + helper
                 for helper in ("config", "run", "watchdog", "alsa-hint")]
        files += ["usr/local/etc/init.d/sendspin", "usr/local/share/pcp-sendspin/devices.awk",
                  "usr/local/share/pcp-sendspin/version", "usr/local/share/pcp-sendspin/release"]
        if online:
            files.append("usr/local/share/pcp-sendspin/online.py")
    else:
        files = ["var/www/js/pcp-sendspin-pairing.js"]
        if online:
            files += ["var/www/cgi-bin/sendspin-online.cgi", "var/www/js/pcp-sendspin-online.js"]
    for filename in files:
        path = tree / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(label + "\n")
    if extra:
        path = tree / extra
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("not owned by the replaceable release\n")
    output = root / (role + ".tcz")
    command(["mksquashfs", tree, output, "-noappend", "-comp", "gzip", "-all-root",
             "-no-xattrs", "-mkfs-time", "0", "-all-time", "0", "-processors", "1", "-quiet"])
    return output


def make_bundle(root, label, keys=None, compatibility=None, web_extra=None):
    from pcp_sendspin.update_bundle import write_update_bundle

    root.mkdir(parents=True, exist_ok=True)
    private, public = keys or make_keypair(root / "keys")
    runtime = make_tcz(root, "runtime", label)
    web = make_tcz(root, "web", label, web_extra)
    target = dict(COMPATIBILITY if compatibility is None else compatibility)
    output = root / "update.pcpsu"
    result = write_update_bundle(runtime, web, output, label, target, private, public)
    return dict(result, bundle=output, runtime=runtime, web=web,
                private_key=private, public_key=public, compatibility=target)


def seed_store(root):
    """Seed factory exactly as the image builder will, without using Store writes."""
    from pcp_sendspin.update_format import read_prefix

    keys = make_keypair(root / "keys")
    fixture_a = make_bundle(root / "A", "test-A", keys=keys)
    fixture_b = make_bundle(root / "B", "test-B", keys=keys)
    state, run, trust = root / "state", root / "run", root / "trust"
    generation = fixture_a["generation"]
    release = state / "updates/releases" / generation
    release.mkdir(parents=True)
    trust.mkdir()
    (trust / "trust.json").write_text(json.dumps({"factory": generation, "compatibility": COMPATIBILITY}))
    shutil.copyfile(keys[1], trust / "update-public-key.pem")
    with fixture_a["bundle"].open("rb") as source:
        raw, signature, _ = read_prefix(source, fixture_a["bundle"].stat().st_size)
    (release / "manifest.txt").write_bytes(raw)
    (release / "manifest.sig").write_bytes(signature)
    (release / "verified.json").write_text(json.dumps({
        "schema": 1, "generation": generation,
        "signature_sha256": hashlib.sha256(signature).hexdigest(),
        "key_sha256": hashlib.sha256(keys[1].read_bytes()).hexdigest(),
    }))
    for name, path in (("pcp-sendspin.tcz", fixture_a["runtime"]),
                       ("pcp-sendspin-www.tcz", fixture_a["web"])):
        shutil.copyfile(path, release / name)
    (state / "updates/selection.json").write_text(json.dumps({"schema": 1, "selected": generation, "previous": None}))
    (state / "sendspin-cli.conf").write_bytes(b"name = unchanged-device\n")
    (state / "enabled").write_bytes(b"yes\n")
    (state / "cpp-state").mkdir()
    (state / "cpp-state/state").write_bytes(b"opaque identity\x00trust\x01volume=23\x00mute=1")
    (state / "sendspin-state.json").write_bytes(b'{"historical_go":true}\n')
    sys.path[:0] = [str(UPDATER), str(ROOT / "pcp_sendspin")]
    return {"a": fixture_a, "b": fixture_b, "keys": keys, "state": state, "run": run, "trust": trust}


def player_data(state):
    return {str(path.relative_to(state)): path.read_bytes() for path in state.rglob("*")
            if path.is_file() and "updates" not in path.relative_to(state).parts}
