import json
import runpy
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

from pcp_sendspin import update_format as wire
from update_fixture import make_bundle, make_keypair


ROOT = Path(__file__).resolve().parents[1]
gate = runpy.run_path(str(ROOT / "scripts/verify-release-pairing.py"))


class ReleasePairingTests(unittest.TestCase):
    def test_candidate_uses_its_own_inspected_rebuild_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            release = root / "release"
            data = make_bundle(release, "test-candidate", compatibility=gate["COMPAT"])
            source = release / "test.rebuild-source.tar.gz"
            def provenance(public):
                with tarfile.open(source, "w:gz") as archive:
                    archive.add(public, arcname="picoreplayer-sendspin/config/update-public-key.pem")
                info = {"output": {"rebuild_source_name": source.name, "rebuild_source_sha256": gate["digest"](source),
                                   "update_bundle_name": data["bundle"].name,
                                   "update_bundle_sha256": gate["digest"](data["bundle"])},
                        "updater": {"factory_generation": data["generation"], "signed_manifest": data["manifest"],
                                    "public_key_sha256": gate["digest"](public)}}
                (release / "test.manifest.json").write_text(json.dumps(info))
            for name in ("good", "wrong"):
                (root / name).mkdir()
            provenance(data["public_key"])
            result = gate["verify_candidate"](release, root / "good")
            self.assertEqual(result["generation"], data["generation"])
            self.assertEqual((root / "good/candidate/player").read_bytes(),
                             b"#!/bin/sh\nprintf '%s\\n' 'test-candidate'\n")
            _, wrong_key = make_keypair(root / "unrelated-key")
            provenance(wrong_key)
            with self.assertRaises(ValueError):
                gate["verify_candidate"](release, root / "wrong")
            self.assertFalse((root / "wrong/candidate/player").exists())

    def test_signed_player_claim_must_match_the_player_actually_executed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = make_bundle(root / "fixture", "test-candidate")
            bundle = data["bundle"]
            with bundle.open("rb") as source:
                raw, _, fields = wire.read_prefix(source, bundle.stat().st_size)
                payloads = source.read()
            bad = raw.replace(fields["player_sha256"].encode(), b"0" * 64)
            manifest = root / "claim"
            manifest.write_bytes(bad)
            signature = subprocess.check_output(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey",
                                                 data["private_key"], "-in", manifest])
            bundle.write_bytes(wire.MAGIC + len(bad).to_bytes(4, "big") + bad + signature + payloads)
            with self.assertRaisesRegex(ValueError, "player"):
                gate["verified_player"](bundle, data["public_key"], data["compatibility"], root / "candidate")
