import os
from pathlib import Path
import subprocess
import tempfile
import unittest


TOOL = (
    Path(__file__).resolve().parents[1]
    / "overlay/runtime/usr/local/bin/pcp-sendspin-alsa-hint"
)


class AlsaHintScriptTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.asound = Path(self.tempdir.name) / "asound.conf"
        self.pcp_config = Path(self.tempdir.name) / "pcp.cfg"
        self.pcp_config.write_text(
            'ALSAeq="yes"\n'
            'EQUAL_OUT_DEVICE="hw:CARD=IQaudIODAC,DEV=0"\n'
        )
        self.pcm_module = Path(self.tempdir.name) / "libasound_module_pcm_equal.so"
        self.ctl_module = Path(self.tempdir.name) / "libasound_module_ctl_equal.so"
        self.caps_module = Path(self.tempdir.name) / "caps.so"
        for runtime_file in (self.pcm_module, self.ctl_module, self.caps_module):
            runtime_file.touch()
        self.env = os.environ.copy()
        self.env.update(
            {
                "SENDSPIN_ASOUND_CONF": str(self.asound),
                "SENDSPIN_PCP_CONFIG": str(self.pcp_config),
                "SENDSPIN_ALSA_PCM_EQUAL_MODULE": str(self.pcm_module),
                "SENDSPIN_ALSA_CTL_EQUAL_MODULE": str(self.ctl_module),
                "SENDSPIN_ALSA_CAPS_MODULE": str(self.caps_module),
            }
        )

    def tearDown(self):
        self.tempdir.cleanup()

    def run_tool(self, check=True):
        return subprocess.run(
            [str(TOOL)],
            env=self.env,
            text=True,
            capture_output=True,
            check=check,
        )

    def test_disabled_equalizer_does_not_advertise_stock_pcm(self):
        self.pcp_config.write_text('ALSAeq="no"\n')
        original = (
            "pcm.equal {\n"
            "    type plug\n"
            "    slave.pcm plugequal\n"
            "}\n"
        )
        self.asound.write_text(original)

        result = self.run_tool()

        self.assertEqual(result.stderr, "")
        self.assertEqual(self.asound.read_text(), original)
        self.assertNotIn('description "ALSA Equalizer"', self.asound.read_text())

    def test_disabled_equalizer_removes_legacy_managed_hint(self):
        self.pcp_config.write_text('ALSAeq="no"\n')
        original = (
            "# unrelated configuration\n"
            "pcm.equal {\n"
            "    hint {\n"
            "        show on\n"
            '        description "ALSA Equalizer"\n'
            "    }\n"
            "    type plug\n"
            "    slave.pcm plugequal\n"
            "}\n"
            "# trailing configuration\n"
        )
        expected = (
            "# unrelated configuration\n"
            "pcm.equal {\n"
            "    type plug\n"
            "    slave.pcm plugequal\n"
            "}\n"
            "# trailing configuration\n"
        )
        self.asound.write_text(original)
        self.asound.chmod(0o640)

        result = self.run_tool()

        self.assertEqual(result.stderr, "")
        self.assertEqual(self.asound.read_text(), expected)
        self.assertEqual(self.asound.stat().st_mode & 0o777, 0o640)

    def test_enabled_equalizer_missing_pcm_module_fails_without_advertising(self):
        self.pcm_module.unlink()
        original = (
            "pcm.equal {\n"
            "    type plug\n"
            "    slave.pcm plugequal\n"
            "}\n"
        )
        self.asound.write_text(original)

        result = self.run_tool(check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("PCM equalizer module is missing", result.stderr)
        self.assertIn(str(self.pcm_module), result.stderr)
        self.assertEqual(self.asound.read_text(), original)

    def test_enabled_equalizer_missing_control_module_fails_without_advertising(self):
        self.ctl_module.unlink()
        original = (
            "pcm.equal {\n"
            "    type plug\n"
            "    slave.pcm plugequal\n"
            "}\n"
        )
        self.asound.write_text(original)

        result = self.run_tool(check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("control equalizer module is missing", result.stderr)
        self.assertIn(str(self.ctl_module), result.stderr)
        self.assertEqual(self.asound.read_text(), original)

    def test_enabled_equalizer_missing_caps_library_fails_without_advertising(self):
        self.caps_module.unlink()
        original = (
            "pcm.equal {\n"
            "    type plug\n"
            "    slave.pcm plugequal\n"
            "}\n"
        )
        self.asound.write_text(original)

        result = self.run_tool(check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("CAPS LADSPA library is missing", result.stderr)
        self.assertIn(str(self.caps_module), result.stderr)
        self.assertEqual(self.asound.read_text(), original)

    def test_enabled_equalizer_without_underlying_device_fails_without_advertising(self):
        self.pcp_config.write_text(
            'ALSAeq="yes"\n'
            'EQUAL_OUT_DEVICE=""\n'
        )
        original = (
            "pcm.equal {\n"
            "    type plug\n"
            "    slave.pcm plugequal\n"
            "}\n"
        )
        self.asound.write_text(original)

        result = self.run_tool(check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("underlying equalizer output is not configured", result.stderr)
        self.assertEqual(self.asound.read_text(), original)

    def test_unknown_equalizer_enablement_fails_without_advertising(self):
        self.pcp_config.write_text(
            'ALSAeq="maybe"\n'
            'EQUAL_OUT_DEVICE="hw:CARD=IQaudIODAC,DEV=0"\n'
        )
        original = (
            "pcm.equal {\n"
            "    type plug\n"
            "    slave.pcm plugequal\n"
            "}\n"
        )
        self.asound.write_text(original)

        result = self.run_tool(check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ALSAeq is not exactly yes or no", result.stderr)
        self.assertEqual(self.asound.read_text(), original)

    def test_duplicate_equalizer_enablement_assignments_fail_closed(self):
        self.pcp_config.write_text(
            'ALSAeq="no"\n'
            'ALSAeq="yes"\n'
            'EQUAL_OUT_DEVICE="hw:CARD=IQaudIODAC,DEV=0"\n'
        )
        original = (
            "pcm.equal {\n"
            "    type plug\n"
            "    slave.pcm plugequal\n"
            "}\n"
        )
        self.asound.write_text(original)

        result = self.run_tool(check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("expected exactly one ALSAeq assignment", result.stderr)
        self.assertEqual(self.asound.read_text(), original)

    def test_missing_pcp_config_fails_without_advertising(self):
        self.pcp_config.unlink()
        original = (
            "pcm.equal {\n"
            "    type plug\n"
            "    slave.pcm plugequal\n"
            "}\n"
        )
        self.asound.write_text(original)

        result = self.run_tool(check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("pCP configuration is missing", result.stderr)
        self.assertEqual(self.asound.read_text(), original)

    def test_adds_copyable_hint_to_generated_equal_pcm_and_is_idempotent(self):
        self.asound.write_text(
            "pcm.equal {\n"
            "    type plug\n"
            "    slave.pcm plugequal\n"
            "}\n\n"
            "pcm.plugequal {\n"
            "    type equal\n"
            "    slave.pcm sound_device\n"
            "}\n"
        )

        self.run_tool()
        once = self.asound.read_text()
        self.run_tool()
        twice = self.asound.read_text()

        self.assertEqual(once, twice)
        self.assertEqual(once.count('description "ALSA Equalizer"'), 1)
        self.assertIn(
            "pcm.equal {\n"
            "    hint {\n"
            "        show on\n"
            '        description "ALSA Equalizer"\n'
            "    }\n"
            "    type plug\n",
            once,
        )
        self.assertIn("slave.pcm plugequal", once)
        self.assertIn("slave.pcm sound_device", once)

    def test_first_run_works_without_stat_and_preserves_mode(self):
        self.asound.write_text(
            "pcm.equal {\n"
            "    type plug\n"
            "    slave.pcm plugequal\n"
            "}\n"
        )
        self.asound.chmod(0o640)
        busybox = Path(
            os.environ.get(
                "PCP_TEST_BUSYBOX",
                "/tmp/pcp-rootfs-final/bin/busybox",
            )
        )
        if not busybox.is_file():
            busybox = Path("/usr/bin/busybox")
        self.assertTrue(busybox.is_file())
        target_bin = Path(self.tempdir.name) / "target-bin"
        target_bin.mkdir()
        for applet in ("awk", "cmp", "cp", "dirname", "grep", "mktemp", "mv", "rm", "sed"):
            (target_bin / applet).symlink_to(busybox)
        self.env["PATH"] = str(target_bin)

        result = self.run_tool(check=False)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("not found", result.stderr.lower())
        self.assertIn('description "ALSA Equalizer"', self.asound.read_text())
        self.assertEqual(self.asound.stat().st_mode & 0o777, 0o640)

    def test_no_equal_pcm_is_a_noop_when_equalizer_is_disabled(self):
        self.pcp_config.write_text('ALSAeq="no"\n')
        original = "pcm.sound_device {\n    type hw\n    card 0\n}\n"
        self.asound.write_text(original)

        self.run_tool()

        self.assertEqual(self.asound.read_text(), original)

    def test_no_equal_pcm_fails_when_equalizer_is_enabled(self):
        original = "pcm.sound_device {\n    type hw\n    card 0\n}\n"
        self.asound.write_text(original)

        result = self.run_tool(check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("pcm.equal is missing", result.stderr)
        self.assertEqual(self.asound.read_text(), original)

    def test_duplicate_equal_pcm_fails_without_replacing_original(self):
        original = "pcm.equal { type plug }\npcm.equal { type plug }\n"
        self.asound.write_text(original)

        result = self.run_tool(check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.asound.read_text(), original)
        self.assertIn("exactly one", result.stderr)

    def test_duplicate_equal_pcm_removes_only_managed_hints_before_failing(self):
        original = (
            "# unrelated configuration\n"
            "pcm.equal {\n"
            "    hint {\n"
            "        show on\n"
            '        description "ALSA Equalizer"\n'
            "    }\n"
            "    type plug\n"
            "}\n"
            "pcm.equal {\n"
            "    hint {\n"
            "        show on\n"
            '        description "ALSA Equalizer"\n'
            "    }\n"
            "    type plug\n"
            "}\n"
            "# trailing configuration\n"
        )
        expected = (
            "# unrelated configuration\n"
            "pcm.equal {\n"
            "    type plug\n"
            "}\n"
            "pcm.equal {\n"
            "    type plug\n"
            "}\n"
            "# trailing configuration\n"
        )
        self.asound.write_text(original)

        result = self.run_tool(check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("exactly one", result.stderr)
        self.assertEqual(self.asound.read_text(), expected)


if __name__ == "__main__":
    unittest.main()
