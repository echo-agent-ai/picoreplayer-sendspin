import json
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class CppPlayerBuilderTests(unittest.TestCase):
    def test_cpp_profile_paths_dependencies_and_private_free_defaults(self):
        from pcp_sendspin import build
        profile = build.RELEASES[build.build_parser().parse_args([]).profile]
        self.assertEqual(profile.name, "pcp-11.1.0-sendspin-cpp-cli-web-updates.3")
        previous = build.RELEASES["pcp-11.1.0-sendspin-cpp-cli-web-updates.2"]
        self.assertFalse(previous.buildable_with_current_overlays)
        self.assertEqual(previous.superseded_by, profile.name)
        self.assertEqual(profile.sendspin_binary_sha256, previous.sendspin_binary_sha256)
        self.assertEqual(profile.image_sha256, "89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9")
        self.assertEqual(profile.player_backend, "cpp")
        self.assertIsNone(profile.sendspin_go_version)
        self.assertEqual(profile.runtime_binary_path, "usr/local/bin/sendspin-cli")
        self.assertEqual(profile.config_filename, "sendspin-cli.conf")
        self.assertIn("avahi.tcz", profile.runtime_dependencies)
        self.assertIn("libasound.tcz", profile.runtime_dependencies)
        self.assertNotIn("pcp-libopus.tcz", profile.runtime_dependencies)
        build.verify_release_patch_provenance(profile)
        paths = {str(p.relative_to(ROOT)) for p in build.rebuild_source_paths(profile)}
        self.assertTrue({"pcp_sendspin/cpp_builder.py", "pcp_sendspin/cpp_inputs.json",
                          "scripts/build-image-clean-room-web-updates.sh",
                          "pcp_sendspin/bootstrap.py", "config/update-public-key.pem"} <= paths)
        with tempfile.TemporaryDirectory() as temporary:
            state = Path(temporary)
            config = build.create_default_config(ROOT / "overlay/runtime/usr/local/bin/pcp-sendspin-config", state)
            self.assertEqual(config.name, profile.config_filename)
            self.assertIn("allow-unpaired = false", config.read_text())
            self.assertEqual([p.name for p in state.iterdir()], [profile.config_filename])

    def test_encrypted_go_profile_is_historical_with_original_pins(self):
        from pcp_sendspin import build
        profile = build.RELEASES["pcp-11.1.0-sendspin-0.1.1-pcp-encrypted.1"]
        self.assertFalse(profile.buildable_with_current_overlays)
        self.assertEqual(profile.sendspin_binary_sha256, "3e2b9784c9013526b199e3c6b6adbe7bb8fac3e5f2539aafc31892ca51b1235f")
        self.assertEqual(build.main(["--profile", profile.name]), 1)

    def test_print_inputs_binds_sources_patches_and_disconnected_toolchain(self):
        result = subprocess.run([str(ROOT / "scripts/build-sendspin-player-cpp.sh"), "--print-inputs"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        inputs = json.loads(result.stdout)
        self.assertEqual(inputs["cli_revision"], "ee76f35f851a468e9eae01f22354a38a98d85129")
        self.assertEqual(inputs["sdk_revision"], "a10289a838a0c3e777efdd73b8ad19506b8f2bc9")
        self.assertIn("@sha256:", inputs["builder_image"])
        self.assertEqual({row["source"] for row in inputs["patches"]}, {"cli", "sdk"})
        self.assertTrue({"cli", "sdk", "opus", "ogg", "noise_c", "cmake", "libasound2-dev",
                         "libavahi-compat-libdnssd-dev"} <= {row["name"] for row in inputs["inputs"]})
        for row in inputs["inputs"] + inputs["patches"]:
            self.assertRegex(row["sha256"], r"^[0-9a-f]{64}$")

    def test_rejects_relative_output_before_building(self):
        result = subprocess.run(
            [str(ROOT / "scripts/build-sendspin-player-cpp.sh"),
             "v0.0.0-pcp-cpp.1", "relative-output"],
            capture_output=True, text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("absolute", result.stderr.lower())
