#!/usr/bin/env python3
"""Approval, detached signing and publication boundaries for Sendspin releases."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # trusted checkout only; never import from an artifact
from pcp_sendspin import update_format as wire
from pcp_sendspin import release_candidate as discovery
from pcp_sendspin.build import RELEASES
from pcp_sendspin.update_bundle import verify_signature, verify_update_bundle


PUBLIC = ROOT / "config/update-public-key.pem"
NUMBER = r"(?:0|[1-9][0-9]{0,8})"
TAG = re.compile(rf"cpp-cli-(v{NUMBER}\.{NUMBER}\.{NUMBER}-pcp\.{NUMBER})-web-updates\.{NUMBER}")
SHA = re.compile("[0-9a-f]{40}")
BASE = "pcp-11.1.0-sendspin-cpp-cli-web-updates.3"
COMPAT = {
    "pcp_version": "11.1.0", "architecture": "aarch64", "bootstrap_abi": "1",
    "base_image_sha256": "89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9",
    "runtime_closure_sha256": "996bd6a97a1e8a248b674ea6375a0f8bb93a35f51f84fe543eb661a7971324cc",
    "config_schema": "cpp-cli-conf-1", "state_schema": "cpp-sdk-1d9ef34a97e5422ce634b162910e60001d213ced",
}
LIMITS = {"runtime.tcz": wire.MAX_BUNDLE, "web.tcz": wire.MAX_BUNDLE, "manifest.txt": wire.MAX_MANIFEST,
          "candidate.json": 128 << 10, "source.tar.gz": 16 << 20, "player.tar.gz": 32 << 20}
TRUSTED_LOCK = json.loads((ROOT / "pcp_sendspin/cpp_inputs.json").read_text())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def regular(path, maximum):
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode) and 0 < st.st_size <= maximum, "Invalid release file: " + path.name)


def read_json(path):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "Duplicate JSON key")
        return obj
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")


def verify_provenance(data, commit, tag, fields, files):
    keys = {"mode", "release", "profile", "source_commit", "player_version", "cli_revision", "sdk_revision",
            "inputs", "patches", "sdk_tag", "dependency_changes", "input_lock_sha256", "binary_sha256",
            "archive_sha256", "requires_state_roundtrip", "compatibility"}
    require(isinstance(data, dict) and set(data) == keys, "Invalid discovery provenance schema")
    version = TAG.fullmatch(tag)
    require(version and fields["release"] == data["release"] == tag, "Release identity mismatch")
    require(SHA.fullmatch(commit) and data["source_commit"] == commit, "Source commit mismatch")
    expected_profile = BASE if tag == "cpp-cli-v1.0.1-pcp.1-web-updates.3" else "pcp-11.1.0-sendspin-" + tag
    require(data["profile"] == expected_profile and data["player_version"] == version[1],
            "Profile/version mismatch")
    require(data["compatibility"] == COMPAT and re.fullmatch(rf"v{NUMBER}\.{NUMBER}\.{NUMBER}", data["sdk_tag"])
            and data["mode"] in ("trial", "discover", "revision")
            and wire.is_digest(data["input_lock_sha256"])
            and data["archive_sha256"] == files["player.tar.gz"]
            and data["binary_sha256"] == fields["player_sha256"], "Invalid build provenance")
    rows = {r["name"]: r for r in data["inputs"]}
    baseline = {r["name"]: r for r in TRUSTED_LOCK["inputs"]}
    require(len(rows) == len(data["inputs"]) and rows.keys() == baseline.keys(), "Unexpected build input set")
    for name, row in rows.items():
        if name in ("cli", "sdk"):
            rev = data[name + "_revision"]
            repo = "sendspin-cpp" + ("-cli" if name == "cli" else "")
            require(isinstance(rev, str) and SHA.fullmatch(rev) and row == dict(baseline[name], revision=rev,
                    url=f"https://codeload.github.com/Sendspin/{repo}/tar.gz/{rev}", sha256=row["sha256"])
                    and wire.is_digest(row["sha256"]), "Invalid immutable source: " + name)
            if rev == baseline[name]["revision"]:
                require(row == baseline[name], "Pinned source archive changed: " + name)
        else:
            require(row == baseline[name], "Unreviewed build dependency: " + name)
    changes = {k: {"from": TRUSTED_LOCK[k], "to": data[k]} for k in ("cli_revision", "sdk_revision")
               if data[k] != TRUSTED_LOCK[k]}
    require(data["dependency_changes"] == changes and type(data["requires_state_roundtrip"]) is bool,
            "Missing dependency/compatibility evidence")
    profile = RELEASES[BASE]
    if data["player_version"] == profile.sendspin_version:
        require(not changes and data["sdk_tag"] == TRUSTED_LOCK["sdk_tag"]
                and data["inputs"] == TRUSTED_LOCK["inputs"] and data["patches"] == TRUSTED_LOCK["patches"]
                and data["input_lock_sha256"] == dict(profile.additional_source_hashes)["pcp_sendspin/cpp_inputs.json"]
                and data["binary_sha256"] == profile.sendspin_binary_sha256
                and data["archive_sha256"] == profile.sendspin_sha256, "Known player pins do not match")
        return
    numeric = tuple(map(int, discovery.RELEASE.fullmatch(tag).groups()))
    pinned = tuple(map(int, discovery.TAG.fullmatch(TRUSTED_LOCK["upstream_release_label"]).groups()))
    require(data["mode"] == "discover" and numeric[:3] > pinned and numeric[3:] == (1, 1)
            and data["requires_state_roundtrip"] and "cli_revision" in changes
            and rows["cli"]["sha256"] != baseline["cli"]["sha256"]
            and data["binary_sha256"] != profile.sendspin_binary_sha256
            and data["archive_sha256"] != profile.sendspin_sha256, "New CLI does not have a new player identity")
    require(data["sdk_tag"] != TRUSTED_LOCK["sdk_tag"] or "sdk_revision" not in changes,
            "Pinned SDK tag revision changed")
    patches = data["patches"]
    require(len(patches) == 2, "Expected both compatibility patches")
    for patch, original in zip(patches, TRUSTED_LOCK["patches"], strict=True):
        require(wire.is_digest(patch["sha256"]) and patch == dict(original, sha256=patch["sha256"]),
                "Unknown patch identity")
        if patch["source"] == "cli":
            content = (ROOT / original["path"]).read_bytes()
            old = f'-pcp.1+{TRUSTED_LOCK["cli_revision"][:8]}"'.encode()
            new = f'-pcp.1+{data["cli_revision"][:8]}"'.encode()
            require(content.count(old) == 1 and patch["sha256"] == wire.sha256(content.replace(old, new)),
                    "Unapproved CLI patch changes")
        else:
            require(patch == original, "Unexpected SDK patch changes")
    lock = dict(TRUSTED_LOCK, upstream_release_label=data["player_version"].split("-")[0],
                appliance_version=data["player_version"], **{k: data[k] for k in
                ("cli_revision", "sdk_revision", "sdk_tag", "inputs", "patches")})
    require(wire.sha256((json.dumps(lock, indent=2) + "\n").encode()) == data["input_lock_sha256"],
            "New CLI input lock does not match provenance")


def verify_candidate(directory, expected_digest, commit, tag):
    """Hashes only. In particular, never extract/source/run either approved archive here."""
    manifest = directory / "manifest.txt"
    regular(directory / "review.json", 128 << 10)
    require(digest(directory / "review.json") == expected_digest, "Reviewed candidate digest mismatch")
    review = read_json(directory / "review.json")
    require(set(review) == {"schema", "files", "evidence"} and review["schema"] == 1, "Invalid review schema")
    require(set(p.name for p in directory.iterdir()) == set(LIMITS) | {"review.json"} and
            set(review["files"]) == set(LIMITS), "Unexpected candidate inventory")
    for name, maximum in LIMITS.items():
        regular(directory / name, maximum)
        require(review["files"][name] == digest(directory / name), "Changed reviewed file: " + name)
    raw = manifest.read_bytes()
    fields = wire.decode_manifest(raw)
    require(wire.encode_manifest(fields) == raw, "Noncanonical manifest")
    wire.check_compatibility(fields, COMPAT)
    total = 12 + len(raw) + 64
    for role in ("runtime", "web"):
        name = role + ".tcz"
        size = (directory / name).stat().st_size
        total += size
        require(fields[role + "_sha256"] == review["files"][name] and fields[role + "_size"] == str(size),
                "Manifest payload mismatch: " + role)
    require(total <= wire.MAX_BUNDLE, "Bundle exceeds receiver limit")
    data = read_json(directory / "candidate.json")
    verify_provenance(data, commit, tag, fields, review["files"])
    evidence = review["evidence"]
    require(evidence["player_sha256"] == fields["player_sha256"] and
            evidence.get("boot_generation") == wire.sha256(raw) and
            all(evidence[k] is True for k in ("image_bundle_equality", "paired_pcm", "boot_rollback", "persistence"))
            and (not data["requires_state_roundtrip"] or evidence.get("old_new_old") is True),
            "Incomplete runtime evidence")
    if data["requires_state_roundtrip"]:
        prior = evidence["roundtrip"]
        require(TAG.fullmatch(prior["previous_release"]) and wire.is_digest(prior["previous_bundle_sha256"]) and
                wire.is_digest(prior["receipt_sha256"]) and prior["candidate_generation"] == wire.sha256(raw),
                "Paired-state trial is missing or belongs to a different generation")
    return fields


def sign(directory, checksum, commit, tag, private_pem, public, output):
    verify_candidate(directory, checksum, commit, tag)
    def openssl(*args, stdin=None):
        result = subprocess.run(["openssl", *args], input=stdin, capture_output=True, timeout=10)
        require(result.returncode == 0, "Invalid signing identity or OpenSSL operation")
        return result.stdout
    configured = openssl("pkey", "-pubin", "-in", public, "-outform", "DER")
    derived = openssl("pkey", "-pubout", "-outform", "DER", stdin=private_pem)
    require(len(configured) == 44 and configured.startswith(bytes.fromhex("302a300506032b6570032100"))
            and derived == configured, "Signing identity does not match installed Ed25519 public key")
    manifest = directory / "manifest.txt"
    sig = openssl("pkeyutl", "-sign", "-rawin", "-inkey", "/dev/stdin", "-in", manifest, stdin=private_pem)
    require(len(sig) == 64, "Not an Ed25519 signature")
    output.mkdir()
    (output / "manifest.sig").write_bytes(sig)
    write_json(output / "binding.json", {"candidate_sha256": checksum, "manifest_sha256": digest(manifest)})
    verify_signature(manifest, output / "manifest.sig", public)


def check_binding(directory, checksum, signature, public):
    path = directory / "manifest.txt"
    require(read_json(signature / "binding.json") == {"candidate_sha256": checksum, "manifest_sha256": digest(path)},
            "Signature binding does not match the reviewed candidate")
    regular(signature / "manifest.sig", 64)
    verify_signature(path, signature / "manifest.sig", public)


def asset_names(tag):
    require(TAG.fullmatch(tag), "Invalid release tag")
    base = "piCorePlayer11.1.0-sendspin-" + tag + "-arm64"
    return [base + ext for ext in (".pcpsu", ".manifest.json", ".rebuild-source.tar.gz")]


def final_inspection(report, image_sha, bundle_sha, source_sha, generation, player_sha, public):
    """Return only public inspection evidence, bound to the detached build."""
    expected = {"image_sha256": image_sha, "bundle_sha256": bundle_sha, "source_sha256": source_sha,
                "factory_generation": generation, "player_sha256": player_sha, "installed_public_key_sha256": digest(public),
                "trust_mode": "portable" if digest(public) == digest(ROOT / "config/update-public-key.pem") else "test",
                "partition_table_and_non_linux_bytes_unchanged": True, "e2fsck_exit": 0,
                "image_bundle_payload_equality": True, "bootstrap_and_shared_web_ownership": True,
                "ed25519_verified_with_installed_public_key": True, "source_bundle_matches_checkout": True,
                "disabled_without_device_keys_or_private_signing_key": True, "physical_pi": False}
    require(wire.is_digest(image_sha) and all(type(report.get(k)) is type(v) and report[k] == v
                                              for k, v in expected.items()), "Final image inspection mismatch")
    return {k: report[k] for k in expected}


def stage_assets(directory, checksum, commit, tag, image_dir, public, output, inspection):
    fields = verify_candidate(directory, checksum, commit, tag)
    bundle, provenance, source = asset_names(tag)
    result = verify_update_bundle(image_dir / bundle, public, COMPAT)
    require(result["manifest"] == fields, "Final bundle does not match approval")
    record = read_json(image_dir / provenance)
    discovery = read_json(directory / "candidate.json")
    require(record["updater"]["public_key_sha256"] == digest(public) and
            record["updater"]["signed_manifest"] == fields and
            record["profile"]["name"] == discovery["profile"] and
            record["player_build_inputs"]["inputs"] == discovery["inputs"] and
            record["player_build_inputs"]["patches"] == discovery["patches"] and
            digest(image_dir / source) == digest(directory / "source.tar.gz") and
            digest(image_dir / bundle) == record["output"]["update_bundle_sha256"] and
            digest(image_dir / (bundle[:-6] + ".img.xz")) == record["output"]["compressed_sha256"],
            "Final build provenance does not match approved inputs")
    record["final_image_inspection"] = final_inspection(inspection, record["output"]["compressed_sha256"],
            record["output"]["update_bundle_sha256"], digest(directory / "source.tar.gz"),
            result["generation"], fields["player_sha256"], public)
    output.mkdir()
    shutil.copyfile(image_dir / bundle, output / bundle)
    shutil.copyfile(image_dir / source, output / source)
    record["release_approval"] = {"commit": commit, "candidate_sha256": checksum, "discovery": discovery,
                                  "evidence": read_json(directory / "review.json")["evidence"]}
    write_json(output / provenance, record)
    sums = "".join(f"{digest(output / name)}  {name}\n" for name in asset_names(tag))
    (output / "SHA256SUMS").write_text(sums)
    return digest(output / "SHA256SUMS")


def verify_assets(directory, tag, checksum):
    names = asset_names(tag)
    require({p.name for p in directory.iterdir()} == set(names) | {"SHA256SUMS"}, "Unexpected release asset")
    for name, maximum in zip(names + ["SHA256SUMS"], [wire.MAX_BUNDLE, 256 << 10, 16 << 20, 2048], strict=True):
        regular(directory / name, maximum)
    sums = "".join(f"{digest(directory / name)}  {name}\n" for name in names)
    require(digest(directory / "SHA256SUMS") == checksum and (directory / "SHA256SUMS").read_text() == sums,
            "Release asset integrity check failed")


def verify_publication(directory, tag, checksum, commit, approved, approved_digest, public):
    verify_assets(directory, tag, checksum)
    fields = verify_candidate(approved, approved_digest, commit, tag)
    bundle, metadata, source = asset_names(tag)
    record = read_json(directory / metadata)
    result = verify_update_bundle(directory / bundle, public, COMPAT)
    inspection = record["final_image_inspection"]
    require(inspection == final_inspection(inspection, record["output"]["compressed_sha256"], digest(directory / bundle),
            digest(directory / source), result["generation"], fields["player_sha256"], public),
            "Unexpected fields in public inspection")
    require(result["manifest"] == fields and
            record["updater"]["public_key_sha256"] == digest(public) and record["updater"]["signed_manifest"] == fields
            and record["output"]["update_bundle_sha256"] == digest(directory / bundle)
            and digest(directory / source) == digest(approved / "source.tar.gz") and
            record["release_approval"] == {"commit": commit, "candidate_sha256": approved_digest,
                                           "discovery": read_json(approved / "candidate.json"),
                                           "evidence": read_json(approved / "review.json")["evidence"]},
            "Public assets do not match signed approval")


def publish(directory, tag, checksum, commit, approved, approved_digest):
    # gh creates a NEW release, never edits an existing draft or replaces an asset.
    verify_publication(directory, tag, checksum, commit, approved, approved_digest, PUBLIC)
    require(SHA.fullmatch(commit), "Invalid publication commit")
    repo = "echo-agent-ai/picoreplayer-sendspin"
    def gh(*args):
        return subprocess.check_output(["gh", *args], text=True)
    def releases():
        pages = json.loads(gh("api", "--paginate", "--slurp", f"repos/{repo}/releases?per_page=100"))
        return [release for page in pages for release in page]
    require(not any(release["tag_name"] == tag for release in releases()),
            "Release already exists (possibly a draft); refusing to reuse it")
    # Existing tag may name a different commit even when no release exists.
    tags = gh("api", f"repos/{repo}/git/matching-refs/tags/{tag}")
    require(not any(ref["ref"] == "refs/tags/" + tag for ref in json.loads(tags)), "Release tag already exists")
    gh("release", "create", tag, "--repo", repo, "--target", commit, "--draft", "--title", tag,
       "--notes", "Signed Sendspin update. SHA256SUMS covers the three downloadable assets.")
    names = asset_names(tag) + ["SHA256SUMS"]
    gh("release", "upload", tag, "--repo", repo, *(str(directory / n) for n in names))
    # Check actual remote bytes, not just upload success or Content-Length.
    with tempfile.TemporaryDirectory() as tmp:
        gh("release", "download", tag, "--repo", repo, "--dir", tmp)
        verify_assets(Path(tmp), tag, checksum)
    candidate = tuple(map(int, discovery.RELEASE.fullmatch(tag).groups()))
    require(candidate > max(discovery.versions(releases(), discovery.RELEASE), default=()),
            "Refusing to promote a stale appliance release")
    gh("release", "edit", tag, "--repo", repo, "--draft=false", "--latest")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--discovery", type=Path, required=True)
    for name in ("sign", "verify", "assemble", "publish"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--digest", required=True)
        cmd.add_argument("--release", required=True)
        cmd.add_argument("--commit", required=True)
        cmd.add_argument("--candidate", required=True, type=Path)
        if name == "publish":
            cmd.add_argument("--assets", required=True, type=Path)
            cmd.add_argument("--approved-digest", required=True)
            continue
        if name in ("sign", "assemble"):
            cmd.add_argument("--public-key", type=Path, default=PUBLIC)
            cmd.add_argument("--output", type=Path, required=True)
        if name == "assemble":
            cmd.add_argument("--signature-dir", required=True, type=Path)
    for cmd in (prep, sub.choices["assemble"]):
        cmd.add_argument("--work", type=Path, required=True)
        cmd.add_argument("--cache", type=Path, required=True)
    prep.add_argument("--commit", required=True)
    prep.add_argument("--output", type=Path, required=True)
    prep.add_argument("--player", type=Path, help="Reuse a checksum-verified, locally built player archive")
    args = parser.parse_args()
    if args.action == "publish":
        publish(args.assets, args.release, args.digest, args.commit, args.candidate, args.approved_digest)
    elif args.action == "sign":
        key = sys.stdin.buffer.read(8193)
        require(0 < len(key) <= 8192, "Missing or oversized signing identity")
        sign(args.candidate, args.digest, args.commit, args.release, key, args.public_key, args.output)
    elif args.action == "verify":
        print(json.dumps(verify_candidate(args.candidate, args.digest, args.commit, args.release), indent=2))
    else:
        from scripts import release_build
        if args.action == "prepare":
            release_build.prepare(args)
        else:
            release_build.assemble(args)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        sys.exit(f"Release gate failed: {error}")
