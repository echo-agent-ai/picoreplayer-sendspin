"""Independent final-image inspection: actual bytes, filesystem and signed payloads."""

import gzip
import hashlib
import json
import lzma
from pathlib import Path, PurePosixPath
import shutil
import struct
import subprocess
import tarfile


# Deployed cpp-web-updates.1 and .2 manifests, independent of the candidate checkout.
DEPLOYED_KEY_SHA256 = "d8080dc6b6b566c830e564062464f85249c832ef2ac33195234a70f22bf87908"
DEPLOYED_KEY_DER_SHA256 = "bd9d015f343d520773ab8a5c1d6979046aa9b7766352913a76fe1a88d0882ed7"
DEPLOYED_COMPATIBILITY = {
    "architecture": "aarch64",
    "base_image_sha256": "89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9",
    "bootstrap_abi": "1",
    "config_schema": "cpp-cli-conf-1",
    "pcp_version": "11.1.0",
    "runtime_closure_sha256": "996bd6a97a1e8a248b674ea6375a0f8bb93a35f51f84fe543eb661a7971324cc",
    "state_schema": "cpp-sdk-1d9ef34a97e5422ce634b162910e60001d213ced",
}


def digest(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def command(*args):
    return subprocess.run([str(arg) for arg in args], capture_output=True, check=True, timeout=90).stdout


def cpio_members(archive):
    data = gzip.decompress(archive)
    position = 0
    found = {}
    while position + 110 <= len(data):
        header = data[position:position + 110]
        assert header[:6] == b"070701"
        values = [int(header[index:index + 8], 16) for index in range(6, 110, 8)]
        size, namesize = values[6], values[11]
        name = data[position + 110:position + 110 + namesize - 1].decode("ascii")
        body = (position + 110 + namesize + 3) & ~3
        if name == "TRAILER!!!":
            return found
        assert name not in found and not name.startswith("/") and ".." not in PurePosixPath(name).parts
        assert values[2] == values[3] == values[5] == 0
        assert values[1] & 0xf000 == 0x8000
        found[name] = (values[1] & 0o777, data[body:body + size])
        position = (body + size + 3) & ~3
    raise AssertionError("Missing CPIO trailer")


def verify_shared_web(members, stock_sources):
    """Bind generated members to the independently extracted pinned stock inputs."""
    from pcp_sendspin.patching import patch_navigation, patch_diagnostics_logs

    receipt = {}
    for name, patch in (("pcp-functions", patch_navigation), ("diag_logs.cgi", patch_diagnostics_logs)):
        path = "usr/local/share/pcp-sendspin/" + name
        assert path in members, "Missing generated shared web helper: " + path
        stock_mode, original = stock_sources[name]
        mode, actual = members[path]
        assert mode == stock_mode == 0o755, "Shared helper mode mismatch: " + name
        expected = patch(original.decode()).encode()
        assert actual == expected, "Shared helper differs from the approved narrow stock patch: " + name
        receipt[name] = {"stock_sha256": hashlib.sha256(original).hexdigest(),
                         "patched_sha256": hashlib.sha256(actual).hexdigest(), "mode": "0755"}
    return receipt


def verify_baseline(artifacts, compatibility, public, checkout_public, *, mode="historical"):
    key = digest(public)
    assert key == digest(checkout_public), "Installed key differs from the checkout"
    if mode in ("portable", "test"):
        assert compatibility == DEPLOYED_COMPATIBILITY, "Incompatible with deployed updater"
        if mode == "test":
            assert key != DEPLOYED_KEY_SHA256, "Test mode requires disposable checkout trust"
            der = command("openssl", "pkey", "-pubin", "-in", public, "-pubout", "-outform", "DER")
            assert hashlib.sha256(der).hexdigest() != DEPLOYED_KEY_DER_SHA256, "Test mode rejects the deployed key"
        else:
            assert key == DEPLOYED_KEY_SHA256, "Installed key differs from deployed production trust"
        return {"trust_mode": mode, "previous_image_preserved": False, "installed_public_key_sha256": key}
    if mode != "historical":
        raise ValueError(f"Unknown trust mode: {mode}")
    previous = artifacts / "releases/cpp-web-updates.1/image/piCorePlayer11.1.0-sendspin-cpp-cli-v0.3.0-pcp.1-web-updates.1-arm64.img.xz"
    assert digest(previous) == "e98bc6c0119b20a27d1ccc53bb0833b9134590cd20b5f1b7e91dd0499e0655af"
    previous_manifest = json.loads(previous.with_suffix("").with_suffix(".manifest.json").read_text())
    assert previous_manifest["updater"]["compatibility"] == compatibility
    assert previous_manifest["updater"]["public_key_sha256"] == key
    return {"trust_mode": mode, "previous_image_preserved": True, "installed_public_key_sha256": key}


def verify_version_stamps(directory, profile):
    assert (directory / "version").read_text() == profile.sendspin_version + "\n"
    assert (directory / "release").read_text() == profile.artifact_version + "\n"


def inspect_image(output, artifacts, work, *, mode="historical"):
    from pcp_sendspin.build import RELEASES, project_input_provenance
    from pcp_sendspin.source_bundle import extract_rebuild_source_bundle

    if not __debug__:
        raise RuntimeError("Image checks require Python assertions")
    root = Path(__file__).resolve().parents[2]
    assert not (work / "partition.ext4").exists(), "Use a new inspection directory"
    subprocess.run(["sha256sum", "--check", "SHA256SUMS"], cwd=output, check=True, capture_output=True)
    manifest_path, = output.glob("*.manifest.json")
    manifest = json.loads(manifest_path.read_text())
    profile = RELEASES[manifest["profile"]["name"]]
    image_path = output / manifest["output"]["compressed_name"]
    stock_archive = artifacts / "cache/piCorePlayer11.1.0-64Bit.img.xz"
    assert digest(stock_archive) == profile.image_sha256
    data = lzma.decompress(image_path.read_bytes())
    stock = lzma.decompress(stock_archive.read_bytes())
    assert hashlib.sha256(data).hexdigest() == manifest["output"]["image_sha256"]
    assert data[:512] == stock[:512] and data[510:512] == b"\x55\xaa"
    entry = data[462:478]
    start, sectors = struct.unpack_from("<II", entry, 8)
    assert (entry[4], start, sectors) == (0x83, 270336, 172032)
    first, last = start * 512, (start + sectors) * 512
    assert len(data) == len(stock) and data[:first] == stock[:first] and data[last:] == stock[last:]
    filesystem = work / "partition.ext4"
    filesystem.write_bytes(data[first:last])
    stock_fs = work / "stock.ext4"
    stock_fs.write_bytes(stock[first:last])
    stock_tcz = work / "stock-web.tcz"
    command("debugfs", "-R", 'dump /tce/optional/pcp-11.1.0-www.tcz "' + str(stock_tcz) + '"', stock_fs)
    command("unsquashfs", "-d", work / "stock-www", stock_tcz)
    del data, stock
    checked = subprocess.run(["e2fsck", "-fn", str(filesystem)], capture_output=True)
    (work / "e2fsck.log").write_bytes(checked.stdout + checked.stderr)
    assert checked.returncode == 0, checked.stdout + checked.stderr
    dump = work / "dump"
    dump.mkdir()
    command("debugfs", "-R", 'rdump /tce "' + str(dump) + '"', filesystem)
    tce = dump / "tce"
    assert (tce / "onboot.lst").read_text().splitlines() == [
        "pcp.tcz", "pcp-11.1.0-www.tcz", "pcp-sendspin.tcz", "pcp-sendspin-www.tcz", "openssl.tcz"]
    bootstrap = work / "bootstrap"
    members = cpio_members((tce / "pcp-sendspin-bootstrap.gz").read_bytes())
    assert digest(tce / "optional/pcp-11.1.0-www.tcz") == digest(stock_tcz)
    stock_helpers = {name: work / "stock-www/var/www/cgi-bin" / name for name in ("pcp-functions", "diag_logs.cgi")}
    shared_web = verify_shared_web(members, {name: (path.stat().st_mode & 0o777, path.read_bytes())
                                            for name, path in stock_helpers.items()})
    for name, (file_mode, payload) in members.items():
        path = bootstrap / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        path.chmod(file_mode)
        assert b"-----BEGIN PRIVATE KEY-----" not in payload
    trust = bootstrap / "usr/local/share/pcp-sendspin-updater"
    public = trust / "update-public-key.pem"
    assert digest(public) == manifest["updater"]["public_key_sha256"]
    assert digest(tce / "pcp-sendspin-bootstrap.gz") == manifest["updater"]["bootstrap_sha256"]
    installed = json.loads((trust / "trust.json").read_text())
    generation = manifest["updater"]["factory_generation"]
    assert installed == {"factory": generation, "compatibility": manifest["updater"]["compatibility"]}
    baseline = verify_baseline(artifacts, installed["compatibility"], public,
                               root / "config/update-public-key.pem", mode=mode)
    for relative in ("usr/local/tce.installed/pcp-sendspin-bootstrap", "usr/local/tce.installed/pcp-sendspin-www",
                     "var/www/cgi-bin/sendspin-update.cgi", "usr/local/bin/pcp-sendspin-log-view"):
        assert relative in members and members[relative][0] == 0o755
    for source in (root / "overlay/bootstrap").rglob("*"):
        if source.is_file():
            assert (bootstrap / source.relative_to(root / "overlay/bootstrap")).read_bytes() == source.read_bytes()
    assert (trust / "update_format.py").read_bytes() == (root / "pcp_sendspin/update_format.py").read_bytes()
    selected = tce / "sendspin/updates"
    assert (selected / "boot-selected").readlink().as_posix() == "releases/" + generation
    assert json.loads((selected / "selection.json").read_text()) == {"schema": 1, "selected": generation, "previous": None}
    release = selected / "releases" / generation
    assert set((selected / "releases").iterdir()) == {release}
    bundle = output / manifest["output"]["update_bundle_name"]
    with bundle.open("rb") as source:
        assert source.read(8) == b"PCPSSU1\n"
        length, = struct.unpack(">I", source.read(4))
        assert 1 <= length <= 4096
        raw = source.read(length)
        signature = source.read(64)
        assert len(signature) == 64
        fields = dict(line.split("=", 1) for line in raw.decode("ascii").splitlines())
        assert fields == manifest["updater"]["signed_manifest"]
        assert all(fields[k] == v for k, v in installed["compatibility"].items())
        assert fields["release"] == profile.artifact_version
        assert hashlib.sha256(raw).hexdigest() == generation
        assert raw == (release / "manifest.txt").read_bytes() and signature == (release / "manifest.sig").read_bytes()
        command("openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", public,
                "-in", release / "manifest.txt", "-sigfile", release / "manifest.sig")
        for role, name, tree in (("runtime", "pcp-sendspin.tcz", "runtime"), ("web", "pcp-sendspin-www.tcz", "www")):
            path = tce / "optional" / name
            assert path.readlink().as_posix() == "../sendspin/updates/boot-selected/" + name
            payload = source.read(int(fields[role + "_size"]))
            assert payload == path.read_bytes()
            assert hashlib.sha256(payload).hexdigest() == fields[role + "_sha256"] == manifest["extensions"][name]
            assert Path(str(path) + ".md5.txt").read_text() == hashlib.md5(payload).hexdigest() + "  " + name + "\n"
            shutil.copyfile(path, work / (role + ".tcz"))
            command("unsquashfs", "-d", work / tree, path)
            for original in (root / "overlay" / tree).rglob("*"):
                if original.is_file():
                    actual = work / tree / original.relative_to(root / "overlay" / tree)
                    assert actual.read_bytes() == original.read_bytes()
                    assert actual.stat().st_mode & 0o777 == original.stat().st_mode & 0o777
            for forbidden in ("var/www/cgi-bin/pcp-functions", "var/www/cgi-bin/sendspin-update.cgi",
                              "usr/local/tce.installed/pcp-sendspin-www", "usr/local/bin/pcp-sendspin-log-view"):
                assert not (work / tree / forbidden).exists()
        assert source.read() == b""
    lock = manifest["player_build_inputs"]
    assert lock == json.loads((root / "pcp_sendspin/cpp_inputs.json").read_text())
    assert (tce / "optional/pcp-sendspin.tcz.dep").read_text().splitlines() == list(profile.runtime_dependencies)
    for row in lock["runtime_extensions"]:
        package = tce / "optional" / row["name"]
        assert digest(package) == row["sha256"]
        if row["name"] not in lock["stock_runtime_extensions"]:
            assert Path(str(package) + ".dep").read_text().splitlines() == row["dependencies"]
    for name, expected in lock["stock_runtime_extensions"].items():
        assert digest(tce / "optional" / name) == expected
    player = work / "runtime/usr/local/bin/sendspin-cli"
    assert digest(player) == profile.sendspin_binary_sha256 == fields["player_sha256"]
    assert player.stat().st_mode & 0o777 == 0o755
    verify_version_stamps(work / "runtime/usr/local/share/pcp-sendspin", profile)
    assert {path.name for path in (tce / "sendspin").iterdir()} == {"updates", "sendspin-cli.conf"}
    assert "allow-unpaired = false" in (tce / "sendspin/sendspin-cli.conf").read_text()
    with tarfile.open(tce / "mydata.tgz") as archive:
        startup = archive.extractfile("usr/local/etc/init.d/pcp_startup.sh").read()
        assert startup.count(b"/usr/local/etc/init.d/sendspin boot") == 1
        assert startup.count(b"# pcp-sendspin-start") == 1 and b"pcp-sendspin-watchdog" in startup
    startup_file = work / "pcp_startup.sh"
    startup_file.write_bytes(startup)
    scripts = [startup_file]
    for tree in (work / "runtime", work / "www", bootstrap):
        for path in tree.rglob("*"):
            assert path.name not in {"cpp-state", "web-token", "control.sock", "identity.json", "ed25519.pem"}
            if path.is_file():
                payload = path.read_bytes()
                assert b"-----BEGIN PRIVATE KEY-----" not in payload
                if payload.startswith(b"#!/bin/sh"):
                    scripts.append(path)
    busybox = artifacts / "cpp-player/stock-inspection/rootfs/bin/busybox"
    for script in scripts:
        command(busybox, "ash", "-n", script)
    source_bundle = output / manifest["output"]["rebuild_source_name"]
    extract_rebuild_source_bundle(source_bundle, work / "source")
    assert digest(source_bundle) == project_input_provenance(profile)["rebuild_source_sha256"]
    return {"image_sha256": digest(image_path), "bundle_sha256": digest(bundle),
            "source_sha256": digest(source_bundle), "factory_generation": generation,
            "partition_table_and_non_linux_bytes_unchanged": True, "e2fsck_exit": checked.returncode,
            "image_bundle_payload_equality": True, "bootstrap_and_shared_web_ownership": True,
            "stock_derived_shared_web": shared_web,
            "ed25519_verified_with_installed_public_key": True, "player_sha256": digest(player),
            "runtime_packages_checked": len(lock["runtime_extensions"]), "target_shell_syntax_files": len(scripts),
            "disabled_without_device_keys_or_private_signing_key": True, **baseline,
            "source_bundle_matches_checkout": True, "physical_pi": False}
