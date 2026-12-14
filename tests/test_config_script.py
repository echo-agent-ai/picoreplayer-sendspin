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
    def test_cpp_config_round_trips_values(self):
        self.run_config("set", "yes", 'Kitchen "Main" \\ DAC', "", "hw:CARD=DAC,DEV=0",
                        "pcm", "100", "85", "48000", "16")
        text = (self.state_dir / "sendspin-cli.conf").read_text()
        self.assertIn('name = Kitchen "Main" \\ DAC\n', text)
        self.assertIn("server = mdns:\n", text)
        self.assertIn("output = hw:CARD=DAC,DEV=0\n", text)
        self.assertIn("max-sample-rate = 48000\n", text)
        self.assertIn("allow-unpaired = false\n", text)
        self.assertEqual(self.run_config("get", "output_delay_ms").stdout.strip(), "85")
        self.assertEqual(self.run_config("get", "name").stdout.strip(), 'Kitchen "Main" \\ DAC')
        self.assertEqual(self.run_config("get", "server").stdout, "\n")
        self.assertTrue((self.state_dir / "enabled").exists())

    def test_cpp_validation_preserves_runtime_state(self):
        player = os.environ.get("CPP_PLAYER")
        if not player:
            self.skipTest("explicit isolated C++ runtime required")
        self.env.pop("SENDSPIN_SKIP_PLAYER_VALIDATION")
        self.env["SENDSPIN_PLAYER"] = player
        self.state_dir.mkdir()
        sentinels = ["cpp-state/state", "player-state/state.json", "security/identity.json", "player.yaml"]
        for name in sentinels:
            file = self.state_dir / name
            file.parent.mkdir(exist_ok=True)
            file.write_bytes((name + " untouched\n").encode())
        before = {name: (self.state_dir / name).read_bytes() for name in sentinels}
        self.run_config("set", "no", "Player", "", "default", "flac", "150", "85", "48000", "16")
        result = self.run_config("set", "yes", "Bad", "", "null:invalid", "flac", "150", "0", "0", "0", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(before, {name: (self.state_dir / name).read_bytes() for name in sentinels})
        self.assertEqual(sorted(p.name for p in (self.state_dir / "cpp-state").iterdir()), ["state"])
        self.assertFalse(list(self.state_dir.glob(".*tmp*")))

    def test_cpp_invalid_save_preserves_config_and_enablement(self):
        self.run_config("set", "no", "Before", "", "", "flac", "150", "0", "0", "0")
        config = self.state_dir / "sendspin-cli.conf"
        before = config.read_bytes()
        for buffer, delay in (("2001", "0"), ("150", "-1"), ("150", "5001")):
            result = self.run_config("set", "yes", "After", "", "", "flac", buffer, delay, "0", "0", check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(config.read_bytes(), before)
            self.assertFalse((self.state_dir / "enabled").exists())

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

    def test_set_writes_native_config_and_enable_marker(self):
        result = self.run_config(
            "set",
            "yes",
            'Kitchen "Main"',
            "",
            "USB Audio: DAC",
            "flac",
            "200",
            "25",
            "48000",
            "16",
        )

        self.assertIn("saved", result.stdout.lower())
        config = (self.state_dir / "sendspin-cli.conf").read_text()
        self.assertIn('name = Kitchen "Main"', config)
        self.assertIn('output = USB Audio: DAC', config)
        self.assertIn("server = mdns:", config)
        self.assertIn('preferred-codec = flac', config)
        self.assertIn("buffer-ms = 200", config)
        self.assertIn("output-delay = 25", config)
        self.assertIn("max-sample-rate = 48000", config)
        self.assertIn("max-bit-depth = 16", config)
        self.assertTrue((self.state_dir / "enabled").exists())

    def test_get_round_trips_saved_values(self):
        self.run_config("set", "no", "Living Room", "ma.local:8927", "", "pcm", "150", "0", "0", "0")

        self.assertEqual(self.run_config("get", "name").stdout.strip(), "Living Room")
        self.assertEqual(self.run_config("get", "server").stdout.strip(), "ma.local:8927")
        self.assertEqual(self.run_config("get", "audio_device").stdout, "\n")
        self.assertEqual(self.run_config("get", "enabled").stdout.strip(), "no")

    def test_set_preserves_legacy_go_identity(self):
        self.state_dir.mkdir(parents=True)
        (self.state_dir / "player.yaml").write_text(
            'name: "Old"\nclient_id: "aa:bb:cc:dd:ee:ff"\n'
        )

        self.run_config("set", "no", "New", "", "", "flac", "150", "0", "48000", "16")

        config = (self.state_dir / "player.yaml").read_text()
        self.assertIn('client_id: "aa:bb:cc:dd:ee:ff"', config)
        self.assertIn('name = New', (self.state_dir / "sendspin-cli.conf").read_text())

    def test_invalid_value_does_not_replace_existing_config(self):
        self.run_config("set", "no", "Before", "", "", "flac", "150", "0", "48000", "16")
        before = (self.state_dir / "sendspin-cli.conf").read_bytes()

        result = self.run_config(
            "set", "yes", "After", "", "", "invalid", "150", "0", "48000", "16", check=False
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("codec", result.stderr.lower())
        self.assertEqual((self.state_dir / "sendspin-cli.conf").read_bytes(), before)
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
        self.assertFalse((self.state_dir / "sendspin-cli.conf").exists())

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
        before = (self.state_dir / "sendspin-cli.conf").read_bytes()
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
        self.assertEqual((self.state_dir / "sendspin-cli.conf").read_bytes(), before)

    def test_player_validation_drops_to_runtime_account_without_state_arguments(self):
        calls = Path(self.tempdir.name) / "validation-calls"
        fake_ssd = Path(self.tempdir.name) / "start-stop-daemon"
        fake_ssd.write_text(
            "#!/bin/sh\n"
            f'printf "%s\\n" "$*" > "{calls}"\n'
            'case "$*" in *--check-config*) exit 0 ;; *) exit 42 ;; esac\n'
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

        invocation = calls.read_text()
        self.assertIn("-c tc:staff", invocation)
        self.assertIn("--exec /bin/true", invocation)
        self.assertIn("--check-config", invocation)
        self.assertNotIn("--state-dir", invocation)
        self.assertNotIn("--server", invocation)
        self.assertEqual(persistent_state.read_text(), "persistent-volume-state\n")
        self.assertFalse(list(self.state_dir.glob(".validate*")))

    def test_validation_never_receives_production_state_on_acceptance_or_rejection(self):
        self.state_dir.mkdir()
        production = self.state_dir / "cpp-state"
        production.mkdir()
        (production / "identity.json").write_text("production-identity")
        validator = Path(self.tempdir.name) / "validator"
        record = Path(self.tempdir.name) / "arguments"
        validator.write_text(
            "#!/bin/sh\n"
            f'printf "%s" "$*" > "{record}"\n'
            'exit "$VALIDATION_REJECT"\n'
        )
        validator.chmod(0o755)
        self.env.pop("SENDSPIN_SKIP_PLAYER_VALIDATION")
        self.env["SENDSPIN_PLAYER"] = str(validator)
        for reject in ("0", "1"):
            with self.subTest(reject=reject):
                self.env["VALIDATION_REJECT"] = reject
                result = self.run_config(
                    "set", "no", "Player", "", "", "flac", "150", "0", "48000", "16", check=False,
                )
                self.assertIn("--check-config", record.read_text())
                self.assertNotIn("--state-dir", record.read_text())
                self.assertNotIn(str(production), record.read_text())
                self.assertEqual((production / "identity.json").read_text(), "production-identity")
                self.assertEqual(result.returncode == 0, reject == "0")


if __name__ == "__main__":
    unittest.main()
