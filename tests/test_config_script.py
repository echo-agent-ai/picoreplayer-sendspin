import os
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "overlay/runtime/usr/local/bin/pcp-sendspin-config"
)


class SendspinConfigScriptTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.state_dir = Path(self.tempdir.name) / "sendspin"
        self.env = os.environ.copy()
        self.env["SENDSPIN_STATE_DIR"] = str(self.state_dir)
        self.env["SENDSPIN_SKIP_PLAYER_VALIDATION"] = "1"
        self.env["SENDSPIN_VALIDATE_AS"] = ""

    def tearDown(self):
        self.tempdir.cleanup()

    def run_config(self, *args, check=True):
        return subprocess.run(
            [str(SCRIPT), *args],
            env=self.env,
            text=True,
            capture_output=True,
            check=check,
        )

    def test_set_writes_valid_yaml_and_enable_marker(self):
        result = self.run_config(
            "set",
            "yes",
            'Kitchen "Main"',
            "",
            "USB Audio: DAC",
            "flac",
            "200",
            "-25",
            "48000",
            "16",
        )

        self.assertIn("saved", result.stdout.lower())
        config = (self.state_dir / "player.yaml").read_text()
        self.assertIn('name: "Kitchen \\"Main\\""', config)
        self.assertIn('audio_device: "USB Audio: DAC"', config)
        self.assertNotIn("server:", config)
        self.assertIn('preferred_codec: "flac"', config)
        self.assertIn("buffer_ms: 200", config)
        self.assertIn("static_delay_ms: -25", config)
        self.assertIn("max_sample_rate: 48000", config)
        self.assertIn("max_bit_depth: 16", config)
        self.assertIn("daemon: true", config)
        self.assertTrue((self.state_dir / "enabled").exists())

    def test_get_round_trips_saved_values(self):
        self.run_config("set", "no", "Living Room", "ma.local:8927", "", "pcm", "150", "0", "0", "0")

        self.assertEqual(self.run_config("get", "name").stdout.strip(), "Living Room")
        self.assertEqual(self.run_config("get", "server").stdout.strip(), "ma.local:8927")
        self.assertEqual(self.run_config("get", "audio_device").stdout, "\n")
        self.assertEqual(self.run_config("get", "enabled").stdout.strip(), "no")

    def test_set_preserves_player_managed_client_id(self):
        self.state_dir.mkdir(parents=True)
        (self.state_dir / "player.yaml").write_text(
            'name: "Old"\nclient_id: "aa:bb:cc:dd:ee:ff"\n'
        )

        self.run_config("set", "no", "New", "", "", "flac", "150", "0", "48000", "16")

        config = (self.state_dir / "player.yaml").read_text()
        self.assertIn('client_id: "aa:bb:cc:dd:ee:ff"', config)
        self.assertIn('name: "New"', config)

    def test_invalid_value_does_not_replace_existing_config(self):
        self.run_config("set", "no", "Before", "", "", "flac", "150", "0", "48000", "16")
        before = (self.state_dir / "player.yaml").read_bytes()

        result = self.run_config(
            "set", "yes", "After", "", "", "invalid", "150", "0", "48000", "16", check=False
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("codec", result.stderr.lower())
        self.assertEqual((self.state_dir / "player.yaml").read_bytes(), before)
        self.assertFalse((self.state_dir / "enabled").exists())

    def test_rejects_multiline_text_and_out_of_range_numbers(self):
        multiline = self.run_config(
            "set", "no", "Bad\nName", "", "", "flac", "150", "0", "48000", "16", check=False
        )
        oversized_buffer = self.run_config(
            "set", "no", "Good", "", "", "flac", "5001", "0", "48000", "16", check=False
        )
        control_character = self.run_config(
            "set", "no", "Bad\tName", "", "", "flac", "150", "0", "48000", "16", check=False
        )

        self.assertNotEqual(multiline.returncode, 0)
        self.assertNotEqual(oversized_buffer.returncode, 0)
        self.assertNotEqual(control_character.returncode, 0)
        self.assertFalse((self.state_dir / "player.yaml").exists())

    def test_disabling_removes_enable_marker(self):
        self.run_config("set", "yes", "Player", "", "", "flac", "150", "0", "48000", "16")
        self.run_config("set", "no", "Player", "", "", "flac", "150", "0", "48000", "16")

        self.assertFalse((self.state_dir / "enabled").exists())
        self.assertEqual(self.run_config("get", "enabled").stdout.strip(), "no")

    def test_web_token_is_stable_and_unpredictable_shape(self):
        first = self.run_config("web-token").stdout.strip()
        second = self.run_config("web-token").stdout.strip()

        self.assertEqual(first, second)
        self.assertRegex(first, r"^[0-9a-f]{48}$")

    def test_invalid_stored_web_token_is_rejected(self):
        self.state_dir.mkdir()
        (self.state_dir / "web-token").write_text("short\n")

        result = self.run_config("web-token", check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid", result.stderr)

    def test_player_rejection_does_not_replace_existing_config(self):
        self.run_config("set", "no", "Before", "", "", "flac", "150", "0", "48000", "16")
        before = (self.state_dir / "player.yaml").read_bytes()
        validator = Path(self.tempdir.name) / "validator"
        validator.write_text("#!/bin/sh\nexit 1\n")
        validator.chmod(0o755)
        self.env.pop("SENDSPIN_SKIP_PLAYER_VALIDATION")
        self.env["SENDSPIN_PLAYER"] = str(validator)

        result = self.run_config(
            "set", "no", "After", "", "", "flac", "150", "0", "48000", "16",
            check=False,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("rejected", result.stderr)
        self.assertEqual((self.state_dir / "player.yaml").read_bytes(), before)

    def test_player_validation_drops_to_runtime_account_with_isolated_state(self):
        calls = Path(self.tempdir.name) / "validation-calls"
        fake_ssd = Path(self.tempdir.name) / "start-stop-daemon"
        fake_ssd.write_text(
            "#!/bin/sh\n"
            f'printf "%s\\n" "$*" > "{calls}"\n'
            "state_file=\n"
            "while [ \"$#\" -gt 0 ]; do\n"
            "    if [ \"$1\" = --state-file ]; then\n"
            "        shift\n"
            "        state_file=$1\n"
            "        break\n"
            "    fi\n"
            "    shift\n"
            "done\n"
            "[ -n \"$state_file\" ] || exit 42\n"
            f'printf "state=%s\\n" "$state_file" >> "{calls}"\n'
            "printf 'validation-only\\n' > \"$state_file\"\n"
            'echo "Connecting to ws://127.0.0.1:1/sendspin"\n'
            "exit 1\n"
        )
        fake_ssd.chmod(0o755)
        self.state_dir.mkdir()
        persistent_state = self.state_dir / "player-state.json"
        persistent_state.write_text("persistent-volume-state\n")
        self.env.pop("SENDSPIN_SKIP_PLAYER_VALIDATION")
        self.env["SENDSPIN_VALIDATE_AS"] = "tc:staff"
        self.env["SENDSPIN_START_STOP_DAEMON"] = str(fake_ssd)
        self.env["SENDSPIN_CHOWN"] = "/bin/true"
        self.env["SENDSPIN_PLAYER"] = "/bin/true"

        self.run_config("set", "no", "Player", "", "", "flac", "150", "0", "48000", "16")

        invocation, state_record = calls.read_text().splitlines()
        self.assertIn("-c tc:staff", invocation)
        self.assertIn("--exec /bin/true", invocation)
        self.assertIn("--state-file", invocation)
        validation_state = Path(state_record.removeprefix("state="))
        self.assertEqual(persistent_state.read_text(), "persistent-volume-state\n")
        self.assertFalse(validation_state.exists())
        self.assertFalse(validation_state.parent.exists())


if __name__ == "__main__":
    unittest.main()
