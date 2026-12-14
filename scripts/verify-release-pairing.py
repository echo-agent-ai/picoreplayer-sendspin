#!/usr/bin/env python3
"""Verify the packaged players against one strict encrypted loopback server."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pcp_sendspin import update_format as wire
from pcp_sendspin.release_candidate import RELEASE
from pcp_sendspin.update_bundle import validate_inventory, verify_update_bundle
from scripts.release import COMPAT, PUBLIC, digest, require
from scripts.release_build import IMAGE
from scripts.release_pilot import fixture


def verified_player(bundle, key, compatibility, work):
    record = verify_update_bundle(bundle, key, compatibility)
    fields = record["manifest"]
    work.mkdir()
    runtime = work / "runtime.tcz"
    with bundle.open("rb") as source, runtime.open("xb") as out:
        raw, _, _ = wire.read_prefix(source, bundle.stat().st_size)
        require(wire.sha256(raw) == record["generation"], "Bundle changed after verification")
        wire.copy_payload(source, out, int(fields["runtime_size"]), fields["runtime_sha256"])
    validate_inventory(runtime, "runtime", fields["release"])
    player = work / "player"
    with player.open("xb") as out:
        subprocess.run(["unsquashfs", "-cat", runtime, "usr/local/bin/sendspin-cli"],
                       stdout=out, check=True, timeout=30)
    require(digest(player) == fields["player_sha256"], "Packaged player does not match signed hash")
    player.chmod(0o555)
    return record


def verify_candidate(release_dir, scratch):
    source, = release_dir.glob("*.rebuild-source.tar.gz")
    bundle, = release_dir.glob("*.pcpsu")
    provenance, = release_dir.glob("*.manifest.json")
    data = json.loads(provenance.read_text())
    output = data["output"]
    for path, prefix in ((source, "rebuild_source"), (bundle, "update_bundle")):
        require(path.name == output[prefix + "_name"] and digest(path) == output[prefix + "_sha256"],
                "Candidate differs from inspected release")
    key = scratch / "candidate-public.pem"
    with tarfile.open(source, "r:gz") as archive:
        member = archive.getmember("picoreplayer-sendspin/config/update-public-key.pem")
        require(member.isfile() and 0 < member.size <= 1024, "Expected candidate public key")
        key.write_bytes(archive.extractfile(member).read())
    updater = data["updater"]
    require(digest(key) == updater["public_key_sha256"], "Public key differs from inspected image")
    record = verified_player(bundle, key, COMPAT, scratch / "candidate")
    require(record["generation"] == updater["factory_generation"] and
            record["manifest"] == updater["signed_manifest"], "Candidate differs from factory generation")
    return record


def run_pairing(previous_bundle, release_dir, artifacts, work):
    work.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(dir=work) as temporary:
        scratch = Path(temporary)
        previous = verified_player(previous_bundle, PUBLIC, COMPAT, scratch / "previous")
        candidate = verify_candidate(release_dir, scratch)
        versions = [RELEASE.fullmatch(r["manifest"]["release"]) for r in (previous, candidate)]
        require(all(versions) and tuple(map(int, versions[0].groups())) < tuple(map(int, versions[1].groups())),
                "Candidate must follow the signed previous release")
        site = fixture(scratch)
        stock = artifacts / "cpp-player/stock-inspection"
        packages = artifacts / "cpp-player/runtime-packages-16"
        argv = ["docker", "run", "--rm", "--pull", "never", "--network", "none", "--read-only",
                "--cap-drop", "ALL", "--cap-add", "SETUID", "--cap-add", "SETGID", "--cap-add", "CHOWN", "--cap-add", "KILL",
                "--security-opt", "no-new-privileges", "--pids-limit", "128", "--memory", "768m",
                "--tmpfs", "/tmp:rw,nosuid,nodev,size=128m", "-e", "PYTHONPATH=/reference"]
        for src, dst in ((site, "/reference"), (stock / "rootfs/lib", "/stock/lib"),
                         (stock / "rootfs/usr/lib", "/stock/usr/lib"),
                         (stock / "libasound/usr/local/lib", "/alsa/lib"), (packages, "/packages"),
                         (scratch / "candidate/player", "/players/candidate"),
                         (scratch / "previous/player", "/players/previous"),
                         (ROOT / "tests/fixtures/release-pairing.py", "/gate.py")):
            argv += ["-v", f"{src.resolve(strict=True)}:{dst}:ro"]
        argv += [IMAGE, "timeout", "-k", "5", "150", "python3", "-B", "/gate.py"]
        result = subprocess.run(argv, check=True, stdout=subprocess.PIPE, timeout=180)
        evidence = json.loads(result.stdout)
    for name, rec in (("previous", previous), ("candidate", candidate)):
        evidence[name] = dict(generation=rec["generation"], **{
            k: rec["manifest"][k] for k in ("release", "state_schema", "runtime_sha256", "web_sha256", "player_sha256")
        })
    (work / "pairing.json").write_text(json.dumps(evidence, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("previous-bundle", "release-dir", "artifacts-root", "work-dir"):
        parser.add_argument("--" + option, type=Path, required=True)
    args = parser.parse_args()
    run_pairing(args.previous_bundle.resolve(), args.release_dir.resolve(), args.artifacts_root.resolve(),
                args.work_dir.resolve())
    print(args.work_dir / "pairing.json")
