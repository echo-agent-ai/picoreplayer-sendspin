import hashlib
import importlib
import io
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

from update_fixture import COMPATIBILITY, ROOT, command, make_bundle, make_keypair, make_tcz


class UpdateBundleTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        try:
            self.publisher = importlib.import_module("pcp_sendspin.update_bundle")
            self.format = importlib.import_module("pcp_sendspin.update_format")
        except ModuleNotFoundError:
            self.fail("Signed update publisher and target-compatible reader are not implemented")

    def verify(self, fixture, path=None, compatibility=None):
        return self.publisher.verify_update_bundle(
            path or fixture["bundle"], fixture["public_key"],
            fixture["compatibility"] if compatibility is None else compatibility)

    def test_signed_roundtrip(self):
        fixture = make_bundle(self.root / "A", "test-A")
        data = fixture["bundle"].read_bytes()
        self.assertEqual(data[:8], b"PCPSSU1\n")
        length = struct.unpack(">I", data[8:12])[0]
        self.assertLessEqual(length, 4096)
        raw, signature, fields = self.format.read_prefix(io.BytesIO(data), len(data))
        self.assertEqual(fields["release"], "test-A")
        self.assertEqual(fields["architecture"], "aarch64")
        self.assertEqual(fields["runtime_sha256"], hashlib.sha256(fixture["runtime"].read_bytes()).hexdigest())
        self.assertEqual(data[12 + length + 64:], fixture["runtime"].read_bytes() + fixture["web"].read_bytes())
        manifest, sig = self.root / "manifest.txt", self.root / "manifest.sig"
        manifest.write_bytes(raw)
        sig.write_bytes(signature)
        command(["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey",
                 fixture["public_key"], "-in", manifest, "-sigfile", sig])
        self.assertEqual(self.verify(fixture)["generation"], hashlib.sha256(raw).hexdigest())
        duplicate = self.root / "duplicate.pcpsu"
        self.publisher.write_update_bundle(fixture["runtime"], fixture["web"], duplicate,
                                           "test-A", fixture["compatibility"],
                                           fixture["private_key"], fixture["public_key"])
        self.assertEqual(data, duplicate.read_bytes())

    def test_detached_assembly_binds_reviewed_payloads_without_private_key(self):
        release = "cpp-cli-v1.0.1-pcp.1-web-updates.3"
        fixture = make_bundle(self.root / "candidate", release)
        local = fixture["bundle"].read_bytes()
        raw, _, _ = self.format.read_prefix(io.BytesIO(local), len(local))
        runtime, web = fixture["runtime"], fixture["web"]
        manifest = self.root / "manifest.txt"
        manifest.write_bytes(self.publisher.create_update_manifest(runtime, web, release, COMPATIBILITY))
        self.assertEqual(manifest.read_bytes(), raw)
        sig = self.root / "manifest.sig"
        command(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", fixture["private_key"],
                 "-in", manifest, "-out", sig])
        fixture["private_key"].unlink()
        destination = self.root / "detached.pcpsu"

        def assemble(web_payload, **credentials):
            return self.publisher.write_update_bundle(runtime, web_payload, destination, release,
                                                      COMPATIBILITY, public_key=fixture["public_key"],
                                                      **credentials)

        assemble(web, signature=sig)
        self.assertEqual(destination.read_bytes(), local)
        destination.unlink()
        changed = make_tcz(self.root / "changed", "web", "different content")
        for web_payload, credentials in ((changed, {"signature": sig}), (web, {}),
                                         (web, {"signature": sig, "private_key": sig})):
            with self.subTest(payload=web_payload, credentials=credentials), self.assertRaises(ValueError):
                assemble(web_payload, **credentials)
            self.assertFalse(destination.exists())
        sig.write_bytes(sig.read_bytes() + b"\n")
        with self.assertRaises(ValueError):
            assemble(web, signature=sig)
        self.assertFalse(destination.exists())

    def test_pre_online_inventory_only_valid_for_historical_release(self):
        runtime = make_tcz(self.root, "runtime", "legacy", online=False)
        web = make_tcz(self.root, "web", "legacy", online=False)
        keys = make_keypair(self.root / "keys")
        for version in ("v0.3.0-pcp.1-web-updates.1", "v1.0.1-pcp.1-web-updates.2"):
            self.publisher.write_update_bundle(runtime, web, self.root / version,
                                               "cpp-cli-" + version, COMPATIBILITY, *keys)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.publisher.write_update_bundle(runtime, web, self.root / "bad.pcpsu",
                                               "cpp-cli-v1.0.1-pcp.1-web-updates.3", COMPATIBILITY, *keys)

    def test_tampered_signature_or_payload_rejected(self):
        fixture = make_bundle(self.root / "A", "test-A")
        data = fixture["bundle"].read_bytes()
        manifest_end = 12 + struct.unpack(">I", data[8:12])[0]
        for offset in (manifest_end, manifest_end + 64, len(data) - 1):
            with self.subTest(offset=offset):
                altered = bytearray(data)
                altered[offset] ^= 1
                path = self.root / "altered.pcpsu"
                path.write_bytes(altered)
                with self.assertRaises(ValueError):
                    self.verify(fixture, path)
        _, wrong_key = make_keypair(self.root / "wrong-key")
        with self.assertRaises(ValueError):
            self.publisher.verify_update_bundle(fixture["bundle"], wrong_key, COMPATIBILITY)

    def test_incompatible_tuple_rejected(self):
        fixture = make_bundle(self.root / "A", "test-A")
        for field, value in (("architecture", "armv7"), ("bootstrap_abi", "2"),
                             ("runtime_closure_sha256", "0" * 64), ("state_schema", "other")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.verify(fixture, compatibility=dict(COMPATIBILITY, **{field: value}))

    def test_framing_rejects_incomplete_extra_and_noncanonical_metadata(self):
        fixture = make_bundle(self.root / "A", "test-A")
        data = fixture["bundle"].read_bytes()
        for content in (data[:-1], data + b"extra", b"badmagic" + data[8:]):
            with self.subTest(size=len(content)):
                path = self.root / "bad.pcpsu"
                path.write_bytes(content)
                with self.assertRaises(ValueError):
                    self.verify(fixture, path)
        raw, _, _ = self.format.read_prefix(io.BytesIO(data), len(data))
        for altered in (raw + b"schema=1\n", raw.replace(b"schema=1\n", b"schema=01\n"),
                        raw.replace(b"release=test-A", b"release=../escape")):
            with self.assertRaises(ValueError):
                self.format.decode_manifest(altered)

    def test_publisher_rejects_bootstrap_payload_and_wrong_signing_key(self):
        with self.assertRaisesRegex(ValueError, "ownership|owned|payload"):
            make_bundle(self.root / "forbidden", "test-A", web_extra="var/www/cgi-bin/sendspin-update.cgi")
        fixture = make_bundle(self.root / "A", "test-A")
        wrong_private, _ = make_keypair(self.root / "wrong")
        with self.assertRaisesRegex(ValueError, "key"):
            self.publisher.write_update_bundle(fixture["runtime"], fixture["web"],
                                               self.root / "wrong.pcpsu", "test-B", COMPATIBILITY,
                                               wrong_private, fixture["public_key"])

    def test_explicit_key_creation_is_private_and_refuses_replacement(self):
        destination = self.root / "private-key"
        script = ROOT / "scripts/create-update-signing-key.sh"
        self.assertTrue(script.exists(), "Explicit signing-key initialization is not implemented")
        command(["sh", script, destination])
        private = destination / "ed25519.pem"
        before = private.read_bytes()
        self.assertEqual(destination.stat().st_mode & 0o777, 0o700)
        self.assertEqual(private.stat().st_mode & 0o777, 0o600)
        result = subprocess.run(["sh", str(script), str(destination)], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(private.read_bytes(), before)
        self.assertEqual(command(["openssl", "pkey", "-in", private, "-pubout"]),
                         (destination / "ed25519-public.pem").read_bytes())

    def test_publisher_rejects_non_ed25519_key_with_64_byte_signatures(self):
        fixture = make_bundle(self.root / "A", "test-A")
        private, public = self.root / "rsa.pem", self.root / "rsa-public.pem"
        command(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:512", "-out", private])
        command(["openssl", "pkey", "-in", private, "-pubout", "-out", public])
        with self.assertRaisesRegex(ValueError, "Ed25519"):
            self.publisher.write_update_bundle(fixture["runtime"], fixture["web"],
                                               self.root / "rsa.pcpsu", "test-B", COMPATIBILITY,
                                               private, public)
