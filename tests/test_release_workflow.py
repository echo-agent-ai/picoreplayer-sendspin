"""The artifact handed to an approver must be the one that gets signed."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from pcp_sendspin import build, update_format as wire
from pcp_sendspin.bootstrap import compatibility_record
from pcp_sendspin.update_bundle import verify_update_bundle, write_update_bundle
from scripts import release as r, release_pilot
from update_fixture import make_keypair, make_tcz


ROOT = Path(__file__).resolve().parents[1]
TAG = "cpp-cli-v1.1.0-pcp.1-web-updates.1"
PROFILE = "pcp-11.1.0-sendspin-" + TAG
COMMIT = "31" * 20


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        profile = build.RELEASES["pcp-11.1.0-sendspin-cpp-cli-web-updates.2"]
        lock = json.loads((ROOT / "pcp_sendspin/cpp_inputs.json").read_text())
        self.candidate = c = self.root / "candidate"
        c.mkdir()
        self.trust = compatibility_record(profile, lock)
        self.private, self.public = make_keypair(self.root / "private")
        seed = self.root / "seed"
        seed.mkdir()
        self.bundle = seed / "out.pcpsu"
        write_update_bundle(make_tcz(seed, "runtime", TAG), make_tcz(seed, "web", TAG),
                            self.bundle, TAG, self.trust, self.private, self.public)
        with self.bundle.open("rb") as stream:
            raw, _, fields = wire.read_prefix(stream, self.bundle.stat().st_size)
        (c / "manifest.txt").write_bytes(raw)
        for role in ("runtime", "web"):
            shutil.copyfile(seed / (role + ".tcz"), c / (role + ".tcz"))
        (c / "source.tar.gz").write_bytes(b"not interpreted in the signer")
        (c / "player.tar.gz").write_bytes(b"not executed in the signer")
        previous_cli = lock["cli_revision"]
        revision = "39" * 20
        lock.update(cli_revision=revision, upstream_release_label="v1.1.0", appliance_version="v1.1.0-pcp.1")
        cli = next(row for row in lock["inputs"] if row["name"] == "cli")
        cli.update(revision=revision, sha256="d9" * 32, url=cli["url"].replace(previous_cli, revision))
        patch_row = next(row for row in lock["patches"] if row["source"] == "cli")
        changed_patch = (ROOT / patch_row["path"]).read_bytes().replace(b"-pcp.1+ee76f35f\"", b"-pcp.1+39393939\"")
        patch_row["sha256"] = hashlib.sha256(changed_patch).hexdigest()
        record = {"release": TAG, "profile": PROFILE, "cli_revision": lock["cli_revision"],
                  "sdk_revision": lock["sdk_revision"], "source_commit": COMMIT, "mode": "discover",
                  "player_version": lock["appliance_version"],
                  "dependency_changes": {"cli_revision": {"from": previous_cli, "to": revision}}, "inputs": lock["inputs"],
                  "patches": lock["patches"], "archive_sha256": digest(c / "player.tar.gz"),
                  "binary_sha256": fields["player_sha256"], "sdk_tag": "v0.10.0",
                  "input_lock_sha256": hashlib.sha256((json.dumps(lock, indent=2) + "\n").encode()).hexdigest(),
                  "requires_state_roundtrip": True, "compatibility": self.trust}
        (c / "candidate.json").write_text(json.dumps(record))
        self.review = dict(schema=1, files={p.name: digest(p) for p in c.iterdir()},
                           evidence=dict(player_sha256=fields["player_sha256"], old_new_old=True, image_bundle_equality=True,
                                         roundtrip=dict(previous_release="cpp-cli-v1.0.1-pcp.1-web-updates.2",
                                                        previous_bundle_sha256="0a" * 32, receipt_sha256="ab" * 32,
                                                        candidate_generation=hashlib.sha256(raw).hexdigest()),
                                         paired_pcm=True, boot_rollback=True, persistence=True,
                                         boot_generation=hashlib.sha256(raw).hexdigest()))
        self.write_review()

    def write_review(self):
        path = self.candidate / "review.json"
        path.write_text(json.dumps(self.review))
        self.digest = digest(path)

    def verify(self, checksum=None):
        return r.verify_candidate(self.candidate, checksum or self.digest, COMMIT, TAG)

    def test_swapped_approval_digest(self):
        with self.assertRaises(ValueError):
            self.verify("0" * 64)

    def test_unresolved_source_revision_even_with_new_digest(self):
        path = self.candidate / "candidate.json"
        record = json.loads(path.read_text())
        record["sdk_revision"] = "main"
        path.write_text(json.dumps(record))
        self.review["files"]["candidate.json"] = digest(path)
        self.write_review()
        with self.assertRaises(ValueError):
            self.verify()

    def sign(self, key, output, tag=TAG):
        return subprocess.run([sys.executable, "-IB", ROOT / "scripts/release.py", "sign", "--candidate",
                               self.candidate, "--digest", self.digest, "--commit", COMMIT, "--release", tag,
                               "--public-key", self.public, "--output", output],
                              input=key.read_bytes(), capture_output=True, timeout=30)

    def test_known_pin_cannot_be_substituted_or_relabelled(self):
        baseline = json.loads((ROOT / "pcp_sendspin/cpp_inputs.json").read_text())
        c = self.candidate
        fields = wire.decode_manifest((c / "manifest.txt").read_bytes())
        record = json.loads((c / "candidate.json").read_text())
        record.update(inputs=baseline["inputs"], patches=baseline["patches"], cli_revision=baseline["cli_revision"],
                      dependency_changes={}, input_lock_sha256=digest(ROOT / "pcp_sendspin/cpp_inputs.json"))
        for tag, profile, version, mode, reason in [
                ("cpp-cli-v1.0.1-pcp.1-web-updates.3", r.BASE, "v1.0.1-pcp.1", "revision", b"Known player pins"),
                (TAG, PROFILE, "v1.1.0-pcp.1", "discover", b"New CLI does not have a new player identity")]:
            with self.subTest(tag=tag):
                record.update(release=tag, profile=profile, player_version=version, mode=mode)
                (c / "candidate.json").write_text(json.dumps(record))
                (c / "manifest.txt").write_bytes(wire.encode_manifest(dict(fields, release=tag)))
                for name in ("candidate.json", "manifest.txt"):
                    self.review["files"][name] = digest(c / name)
                generation = digest(c / "manifest.txt")
                self.review["evidence"]["roundtrip"]["candidate_generation"] = generation
                self.review["evidence"]["boot_generation"] = generation
                self.write_review()
                out = self.root / tag
                result = self.sign(self.private, out, tag)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(reason, result.stderr)
                self.assertFalse(out.exists())

    def test_another_successful_boot_does_not_authorize_this_manifest(self):
        self.review["evidence"]["boot_generation"] = "04" * 32
        self.write_review()
        with self.assertRaises(ValueError):
            self.verify()
        (self.root / "boot.json").write_text(json.dumps({"candidate_generation": "04" * 32}))
        (self.root / "inspection.json").write_text(json.dumps({"factory_generation": digest(self.candidate / "manifest.txt")}))
        with patch.object(release_pilot, "run"), self.assertRaisesRegex(ValueError, "did not select the inspected"):
            release_pilot.check(self.root, self.root, self.root, self.root, {})

    def test_wrong_signing_identity_publishes_nothing(self):
        bad, _ = make_keypair(self.root / "other")
        out = self.root / "signature"
        result = self.sign(bad, out)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"does not match", result.stderr)
        self.assertFalse(out.exists())

    def test_detached_signer_and_public_asset_boundary(self):
        signed = self.root / "signature"
        result = self.sign(self.private, signed)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual({p.name for p in signed.iterdir()}, {"manifest.sig", "binding.json"})
        r.check_binding(self.candidate, self.digest, signed, self.public)
        out = self.root / "image"
        out.mkdir()
        base = "piCorePlayer11.1.0-sendspin-" + TAG + "-arm64"
        bundle = out / (base + ".pcpsu")
        c = self.candidate
        write_update_bundle(c / "runtime.tcz", c / "web.tcz", bundle, TAG, self.trust, public_key=self.public,
                            signature=signed / "manifest.sig")
        self.assertEqual(bundle.read_bytes(), self.bundle.read_bytes())
        manifest = verify_update_bundle(bundle, self.public, self.trust)["manifest"]
        record = json.loads((c / "candidate.json").read_text())
        image = out / (base + ".img.xz")
        image.write_bytes(b"local-only image; separately tested on ARM64")
        shutil.copyfile(c / "source.tar.gz", out / (base + ".rebuild-source.tar.gz"))
        metadata = {"updater": {"public_key_sha256": digest(self.public), "signed_manifest": manifest},
                    "profile": {"name": PROFILE}, "output": {"compressed_sha256": digest(image),
                    "update_bundle_sha256": digest(bundle)}, "player_build_inputs": record}
        (out / (base + ".manifest.json")).write_text(json.dumps(metadata))
        public = self.root / "public"
        inspection = dict(image_sha256=digest(image), bundle_sha256=digest(bundle), source_sha256=digest(c / "source.tar.gz"),
                          factory_generation=digest(c / "manifest.txt"), player_sha256=manifest["player_sha256"],
                          trust_mode="test", installed_public_key_sha256=digest(self.public), e2fsck_exit=0,
                          partition_table_and_non_linux_bytes_unchanged=True, image_bundle_payload_equality=True,
                          bootstrap_and_shared_web_ownership=True, ed25519_verified_with_installed_public_key=True,
                          source_bundle_matches_checkout=True, disabled_without_device_keys_or_private_signing_key=True,
                          physical_pi=False, private_work_dir="/scratch/private")
        for field in ("image_sha256", "bundle_sha256", "factory_generation"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "Final image inspection mismatch"):
                r.stage_assets(c, self.digest, COMMIT, TAG, out, self.public, public, dict(inspection, **{field: "ff" * 32}))
        checksum = r.stage_assets(c, self.digest, COMMIT, TAG, out, self.public, public, inspection)
        published = json.loads((public / (base + ".manifest.json")).read_text())
        self.assertIn("final_image_inspection", published)
        self.assertEqual(published["final_image_inspection"]["image_sha256"], digest(image))
        self.assertNotIn("private_work_dir", published["final_image_inspection"])
        r.verify_publication(public, TAG, checksum, COMMIT, c, self.digest, self.public)
        subprocess.run(["sha256sum", "--check", "SHA256SUMS"], cwd=public, check=True, capture_output=True)
        self.assertEqual({p.name for p in public.iterdir()}, {"SHA256SUMS", bundle.name,
                         base + ".manifest.json", base + ".rebuild-source.tar.gz"})
        # The remote API isn't contacted in tests. Simulate an incomplete
        # draft download; the real publisher must not make it public.
        remote = self.root / "draft"
        def gh(argv, text):
            if argv[1] == "api":
                return "[]"
            action = argv[2]
            if action == "create":
                remote.mkdir()
            elif action == "upload":
                for path in argv[6:]:
                    shutil.copy(path, remote)
            elif action == "download":
                for path in remote.iterdir():
                    if path.suffix != ".pcpsu":
                        shutil.copy(path, argv[-1])
            elif action == "edit":
                (remote / "published").touch()
            else:
                self.fail(f"unexpected release operation {action}")
            return ""
        with patch.object(r, "PUBLIC", self.public), patch.object(subprocess, "check_output", gh):
            with self.assertRaisesRegex(ValueError, "Unexpected release asset"):
                r.publish(public, TAG, checksum, COMMIT, c, self.digest)
        self.assertEqual(set(p.name for p in remote.iterdir()), set(p.name for p in public.iterdir()))
        (public / bundle.name).write_bytes(b"changed after staging")
        with self.assertRaises(ValueError):
            r.verify_assets(public, TAG, checksum)

    def test_new_stable_release_while_draft_uploads_blocks_latest(self):
        local = self.root / "staged"
        local.mkdir()
        names = r.asset_names(TAG)
        for name in names:
            (local / name).write_bytes(b"fixture")
        sums = local / "SHA256SUMS"
        sums.write_text("".join(f"{digest(local / n)}  {n}\n" for n in names))
        downloaded = promoted = False
        def gh(argv, text):
            nonlocal downloaded, promoted
            if argv[1] == "api":
                if "--slurp" in argv and downloaded:
                    return json.dumps([[dict(tag_name="cpp-cli-v1.1.0-pcp.1-web-updates.10",
                                             draft=False, prerelease=False)]])
                return "[]"
            if argv[2] == "download":
                shutil.copytree(local, argv[-1], dirs_exist_ok=True)
                downloaded = True
            if argv[2] == "edit":
                promoted = True
            return ""
        with patch.object(r, "verify_publication"), patch.object(subprocess, "check_output", gh):
            with self.assertRaises(ValueError):
                r.publish(local, TAG, digest(sums), COMMIT, self.candidate, self.digest)
        self.assertTrue(downloaded)
        self.assertFalse(promoted)

    def test_manifest_must_match_reviewed_payload_even_with_new_digest(self):
        path = self.candidate / "manifest.txt"
        path.write_bytes(path.read_bytes().replace(self.review["files"]["runtime.tcz"].encode(),
                                                    b"0" * 64))
        self.review["files"]["manifest.txt"] = digest(path)
        self.write_review()
        with self.assertRaises(ValueError):
            self.verify()
