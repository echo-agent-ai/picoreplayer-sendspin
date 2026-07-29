import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from urllib.parse import urlencode


PROJECT = Path(__file__).resolve().parents[1]
CGI = PROJECT / "overlay/www/var/www/cgi-bin/sendspin.cgi"
CONFIG_TOOL = PROJECT / "overlay/runtime/usr/local/bin/pcp-sendspin-config"


class SendspinCgiTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        self.cgi_dir = self.root / "cgi-bin"
        self.cgi_dir.mkdir()
        (self.cgi_dir / "pcp-functions").write_text(
            "#!/bin/sh\n"
            "HTTPD=\"$SENDSPIN_HTTPD\"\n"
            "pcp_html_head() { echo HEAD; }\n"
            "pcp_picoreplayers_toolbar() { :; }\n"
            "pcp_controls() { :; }\n"
            "pcp_banner() { echo BANNER; }\n"
            "pcp_navigation() { echo NAVIGATION; }\n"
            "pcp_footer() { echo FOOTER; }\n"
            "pcp_copyright() { echo COPYRIGHT; }\n"
        )
        self.decoder = self.root / "decoder"
        self.decoder.write_text(
            "#!/usr/bin/env python3\n"
            "import sys, urllib.parse\n"
            "assert sys.argv[1] == '-d'\n"
            "print(urllib.parse.unquote_plus(sys.argv[2]), end='')\n"
        )
        self.decoder.chmod(0o755)
        self.service_calls = self.root / "service-calls"
        self.service = self.root / "service"
        self.service.write_text(
            "#!/bin/sh\n"
            "echo \"$*\" >> \"$SENDSPIN_SERVICE_CALLS\"\n"
            "if [ \"${SENDSPIN_SERVICE_FAIL_RESTART:-}\" = 1 ] && [ \"$1\" = restart ]; then echo 'Squeezelite conflict' >&2; exit 1; fi\n"
            "case \"$1\" in\n"
            "  devices) printf '%s' \"$SENDSPIN_DEVICE_OUTPUT\"; exit \"${SENDSPIN_DEVICE_STATUS:-0}\";;\n"
            "  status) echo 'Sendspin is not running.'; exit 1;;\n"
            "esac\n"
            "exit 0\n"
        )
        self.service.chmod(0o755)
        self.state = self.root / "state"
        env = os.environ.copy()
        env.update(
            {
                "SENDSPIN_CONFIG_TOOL": str(CONFIG_TOOL),
                "SENDSPIN_SERVICE": str(self.service),
                "SENDSPIN_SERVICE_CALLS": str(self.service_calls),
                "SENDSPIN_STATE_DIR": str(self.state),
                "SENDSPIN_HTTPD": str(self.decoder),
                "SENDSPIN_SKIP_PLAYER_VALIDATION": "1",
                "SENDSPIN_DEVICE_OUTPUT": "sendspin-audio-devices-v1\n",
                "QUERY_STRING": "",
            }
        )
        self.env = env

    def tearDown(self):
        self.tempdir.cleanup()

    def run_cgi(self, query="", check=True, method=None):
        env = self.env.copy()
        method = method or ("POST" if query else "GET")
        env["REQUEST_METHOD"] = method
        if method == "POST":
            env["QUERY_STRING"] = ""
            env["CONTENT_TYPE"] = "application/x-www-form-urlencoded"
            env["CONTENT_LENGTH"] = str(len(query.encode()))
            request_body = query
        else:
            env["QUERY_STRING"] = query
            request_body = ""
        return subprocess.run(
            [str(CGI)],
            cwd=self.cgi_dir,
            env=env,
            input=request_body,
            text=True,
            capture_output=True,
            check=check,
        )

    def save_query(self, **overrides):
        token = subprocess.run(
            [str(CONFIG_TOOL), "web-token"], env=self.env, text=True,
            capture_output=True, check=True,
        ).stdout.strip()
        values = {
            "ACTION": "Save",
            "CSRF_TOKEN": token,
            "ENABLED": "yes",
            "NAME": "Living Room",
            "SERVER": "",
            "AUDIO_DEVICE": "",
            "CODEC": "flac",
            "BUFFER_MS": "150",
            "STATIC_DELAY_MS": "0",
            "MAX_SAMPLE_RATE": "48000",
            "MAX_BIT_DEPTH": "16",
        }
        values.update(overrides)
        return urlencode(values)

    def test_renders_saved_values_with_html_escaping(self):
        subprocess.run(
            [
                str(CONFIG_TOOL), "set", "no", 'Kitchen <Main> & "Dining"', "", "USB > DAC",
                "flac", "150", "0", "48000", "16",
            ],
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        )

        result = self.run_cgi()

        self.assertIn("HEAD", result.stdout)
        self.assertIn("NAVIGATION", result.stdout)
        self.assertIn("Sendspin Settings", result.stdout)
        self.assertIn("Kitchen &lt;Main&gt; &amp; &quot;Dining&quot;", result.stdout)
        self.assertIn("USB &gt; DAC", result.stdout)
        self.assertNotIn('value="Kitchen <Main>', result.stdout)
        self.assertIn('method="post"', result.stdout)
        self.assertIn('name="CSRF_TOKEN"', result.stdout)

    def test_enable_checkbox_uses_pcp_visible_control_markup(self):
        result = self.run_cgi()

        self.assertRegex(
            result.stdout,
            r'<input id="sendspin-enabled" type="checkbox" '
            r'name="ENABLED" value="yes"[^>]*>'
            r'\s*<label for="sendspin-enabled">&#8239;</label>',
        )

    def test_device_dropdown_uses_raw_identifiers_and_friendly_labels(self):
        self.env["SENDSPIN_DEVICE_OUTPUT"] = (
            "sendspin-audio-devices-v1\n"
            "0\tequal\tALSA+Equalizer\n"
            "1\thw%3ACARD%3DIQaudIODAC\tIQaudio+DAC+Pro%2FXLR\n"
        )
        subprocess.run(
            [str(CONFIG_TOOL), "set", "no", "Kitchen", "", "equal", "flac", "150", "0", "48000", "16"],
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        )

        result = self.run_cgi()

        self.assertIn('<select name="AUDIO_DEVICE"', result.stdout)
        self.assertIn('<option value="">System default (no explicit device)</option>', result.stdout)
        self.assertIn('<option value="equal" selected>ALSA Equalizer (equal)</option>', result.stdout)
        self.assertIn(
            '<option value="hw:CARD=IQaudIODAC">IQaudio DAC Pro/XLR (hw:CARD=IQaudIODAC) [system default]</option>',
            result.stdout,
        )

    def test_device_dropdown_preserves_saved_device_when_temporarily_missing(self):
        self.env["SENDSPIN_DEVICE_OUTPUT"] = (
            "sendspin-audio-devices-v1\n"
            "0\tequal\tALSA+Equalizer\n"
        )
        subprocess.run(
            [str(CONFIG_TOOL), "set", "no", "Kitchen", "", "usb-disconnected", "flac", "150", "0", "48000", "16"],
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        )

        result = self.run_cgi()

        self.assertIn(
            '<option value="usb-disconnected" selected>Saved device currently unavailable (usb-disconnected)</option>',
            result.stdout,
        )
        self.assertIn('<option value="equal">ALSA Equalizer (equal)</option>', result.stdout)

    def test_device_dropdown_escapes_identifiers_and_labels_and_keeps_duplicate_labels(self):
        self.env["SENDSPIN_DEVICE_OUTPUT"] = (
            "sendspin-audio-devices-v1\n"
            "0\tid%22%3E%3Cscript%3E%26%27\tDAC+%3CMain%3E+%26+%22Music%22\n"
            "0\tdevice-one\tDuplicate+DAC\n"
            "0\tdevice-two\tDuplicate+DAC\n"
        )

        result = self.run_cgi()

        self.assertNotIn("<script>", result.stdout)
        self.assertIn('value="id&quot;&gt;&lt;script&gt;&amp;&#39;"', result.stdout)
        self.assertIn('DAC &lt;Main&gt; &amp; &quot;Music&quot;', result.stdout)
        self.assertIn('value="device-one">Duplicate DAC (device-one)</option>', result.stdout)
        self.assertIn('value="device-two">Duplicate DAC (device-two)</option>', result.stdout)

    def test_device_dropdown_defaults_safely_when_enumeration_is_empty_or_fails(self):
        empty = self.run_cgi()
        self.assertIn(
            '<option value="" selected>System default (no explicit device)</option>',
            empty.stdout,
        )

        self.env["SENDSPIN_DEVICE_STATUS"] = "1"
        self.env["SENDSPIN_DEVICE_OUTPUT"] = "enumeration failed <unsafe>"
        failed = self.run_cgi()
        self.assertIn(
            '<option value="" selected>System default (no explicit device)</option>',
            failed.stdout,
        )
        self.assertIn("Could not enumerate playback devices", failed.stdout)
        self.assertNotIn("<unsafe>", failed.stdout)

    def test_device_help_explains_equalizer_lifecycle_and_physical_bypass(self):
        result = self.run_cgi()

        self.assertIn("pCP Tweaks", result.stdout)
        self.assertIn("disable ALSA Equalizer and reboot", result.stdout)
        self.assertIn("enable it to download its extension and reboot", result.stdout)
        self.assertIn("correct underlying DAC", result.stdout)
        self.assertIn("physical DAC bypasses EQ", result.stdout)

    def test_corrupted_numeric_config_is_html_escaped(self):
        self.run_cgi(self.save_query())
        config = self.state / "player.yaml"
        config.write_text(config.read_text().replace(
            "buffer_ms: 150", 'buffer_ms: "\\\" onfocus=\\\"alert(1)"',
        ))

        result = self.run_cgi()

        self.assertNotIn('value="" onfocus=', result.stdout)
        self.assertIn('name="BUFFER_MS" min="20" max="5000" value="&quot;', result.stdout)

    def test_save_writes_configuration_and_restarts_when_enabled(self):
        result = self.run_cgi(self.save_query(
            NAME="Office", SERVER="ma.local:8927", AUDIO_DEVICE="equal",
        ))

        config = (self.state / "player.yaml").read_text()
        self.assertIn('name: "Office"', config)
        self.assertIn('server: "ma.local:8927"', config)
        self.assertIn('audio_device: "equal"', config)
        self.assertTrue((self.state / "enabled").exists())
        self.assertIn("restart", self.service_calls.read_text())
        self.assertIn("configuration saved", result.stdout.lower())

    def test_disable_stops_service(self):
        self.run_cgi(self.save_query(ENABLED="no"))

        self.assertFalse((self.state / "enabled").exists())
        self.assertIn("stop", self.service_calls.read_text())

    def test_reports_saved_config_but_failed_restart_as_error(self):
        self.env["SENDSPIN_SERVICE_FAIL_RESTART"] = "1"

        result = self.run_cgi(self.save_query(NAME="Office"))

        self.assertIn('class="error"', result.stdout)
        self.assertIn("Squeezelite conflict", result.stdout)
        self.assertIn('name: "Office"', (self.state / "player.yaml").read_text())

    def test_query_value_is_never_evaluated_as_shell(self):
        marker = self.root / "owned"
        malicious_name = f"$(touch {marker})"

        self.run_cgi(self.save_query(NAME=malicious_name))

        self.assertFalse(marker.exists())
        self.assertIn(f'name: "{malicious_name}"', (self.state / "player.yaml").read_text())

    def test_invalid_save_reports_error_without_replacing_config(self):
        self.run_cgi(self.save_query(NAME="Before", ENABLED="no"))
        before = (self.state / "player.yaml").read_bytes()

        result = self.run_cgi(self.save_query(NAME="After", CODEC="bogus"), check=False)

        self.assertEqual(result.returncode, 0)
        self.assertIn("codec", result.stdout.lower())
        self.assertEqual((self.state / "player.yaml").read_bytes(), before)

    def test_get_request_cannot_mutate_configuration(self):
        result = self.run_cgi(self.save_query(NAME="Cross Site"), method="GET")

        self.assertFalse((self.state / "player.yaml").exists())
        self.assertEqual(self.service_calls.read_text().strip(), "devices\nstatus")
        self.assertNotIn("configuration saved", result.stdout.lower())

    def test_post_with_invalid_csrf_token_is_rejected(self):
        query = self.save_query(NAME="Cross Site").replace("CSRF_TOKEN=", "CSRF_TOKEN=bad")

        result = self.run_cgi(query)

        self.assertFalse((self.state / "player.yaml").exists())
        self.assertEqual(self.service_calls.read_text().strip(), "devices\nstatus")
        self.assertIn("request token", result.stdout.lower())

    def test_oversized_post_is_rejected_before_reading_body(self):
        env = self.env.copy()
        env.update({
            "REQUEST_METHOD": "POST",
            "CONTENT_TYPE": "application/x-www-form-urlencoded",
            "CONTENT_LENGTH": "999999999999999999999999",
        })

        result = subprocess.run(
            [str(CGI)], cwd=self.cgi_dir, env=env, input="", text=True,
            capture_output=True, check=True,
        )

        self.assertIn("too large", result.stdout.lower())


if __name__ == "__main__":
    unittest.main()
