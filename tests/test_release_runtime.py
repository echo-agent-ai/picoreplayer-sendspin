import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests/fixtures"))
import inspect_update_image as inspection
from update_fixture import make_keypair


class ReleaseRuntimeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.production = self.work / "production.pem"
        self.production.write_bytes(b"-----BEGIN PUBLIC KEY-----\n"
                                   b"MCowBQYDK2VwAyEAHvR1AYoKxxKXEM95xQfm6MIPB86DNmDX2eqesgDgQt4=\n"
                                   b"-----END PUBLIC KEY-----\n")
        self.compatibility = {
            "architecture": "aarch64",
            "base_image_sha256": "89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9",
            "bootstrap_abi": "1",
            "config_schema": "cpp-cli-conf-1",
            "pcp_version": "11.1.0",
            "runtime_closure_sha256": "996bd6a97a1e8a248b674ea6375a0f8bb93a35f51f84fe543eb661a7971324cc",
            "state_schema": "cpp-sdk-1d9ef34a97e5422ce634b162910e60001d213ced",
        }

    def test_portable_compares_to_deployed_baseline_without_claiming_previous_image_check(self):
        with self.assertRaises(FileNotFoundError):
            inspection.verify_baseline(self.work, self.compatibility, self.production, self.production)
        checks = inspection.verify_baseline(self.work, self.compatibility, self.production,
                                            self.production, mode="portable")
        self.assertFalse(checks["previous_image_preserved"])
        self.assertEqual(checks["trust_mode"], "portable")
        with self.assertRaises(AssertionError):
            inspection.verify_baseline(self.work, dict(self.compatibility, bootstrap_abi="2"),
                                       self.production, self.production, mode="portable")

    def test_test_trust_requires_disposable_checkout_and_matching_installed_key(self):
        _, public = make_keypair(self.work / "disposable")
        production_crlf = self.work / "production-crlf.pem"
        production_crlf.write_bytes(self.production.read_bytes().replace(b"\n", b"\r\n"))
        verify = inspection.verify_baseline
        checks = verify(self.work, self.compatibility, public, public, mode="test")
        self.assertEqual(checks["trust_mode"], "test")
        for installed, checkout, mode in ((public, public, "portable"),
                                          (public, self.production, "test"),
                                          (self.production, self.production, "test"),
                                          (production_crlf, production_crlf, "test")):
            with self.subTest(mode=mode, checkout=checkout), self.assertRaises(AssertionError):
                verify(self.work, self.compatibility, installed, checkout, mode=mode)
        with self.assertRaises(AssertionError):
            verify(self.work, dict(self.compatibility, state_schema="new"), public, public, mode="test")

    def test_exact_profile_version_not_hardcoded_to_first_cli_101_build(self):
        profile = SimpleNamespace(sendspin_version="v2.0.0-pcp.1",
                                  artifact_version="cpp-cli-v2.0.0-pcp.1-web-updates.1")
        (self.work / "release").write_text(profile.artifact_version + "\n")
        (self.work / "version").write_text("v2.0.0-pcp.1\n")
        inspection.verify_version_stamps(self.work, profile)
        (self.work / "version").write_text("v1.0.1-pcp.1\n")
        with self.assertRaises(AssertionError):
            inspection.verify_version_stamps(self.work, profile)
