import os
import json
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
    def test_cpp_timing_controls_show_native_ranges_and_effective_status(self):
        result = self.run_cgi(self.save_query(OUTPUT_DELAY_MS="85"))
        self.assertIn('name="BUFFER_MS" min="10" max="2000"', result.stdout)
        self.assertIn('name="OUTPUT_DELAY_MS" min="0" max="5000" value="85"', result.stdout)
        self.assertIn("ALSA output buffer", result.stdout)
        self.assertIn("delivers audio earlier", result.stdout)
        self.assertIn("output delay: 200 ms", result.stdout)
        self.assertIn("Player connection and audio state", result.stdout)
        self.assertIn('href="/cgi-bin/sendspin-update.cgi"', result.stdout)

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
            "  security-status) printf 'client_id=device<id>\\npaired=yes\\nallow_unpaired=no\\n'; exit 0;;\n"
            "  pairing-token) printf 'TOKEN<private>&\\n'; exit \"${SENDSPIN_SECURITY_STATUS:-0}\";;\n"
            "  pairing-code) printf '%s' \"${SENDSPIN_PAIRING_CODE-012345}\"; exit \"${SENDSPIN_PAIRING_CODE_STATUS:-0}\";;\n"
            "  pairing-status) printf '%s' \"$SENDSPIN_PAIRING_SNAPSHOT\"; exit \"${SENDSPIN_PAIRING_CODE_STATUS:-0}\";;\n"
            "  reset-pairings|require-pairing|allow-unpaired) exit \"${SENDSPIN_SECURITY_STATUS:-0}\";;\n"
            "  devices) printf '%s' \"$SENDSPIN_DEVICE_OUTPUT\"; exit \"${SENDSPIN_DEVICE_STATUS:-0}\";;\n"
            "  status) echo \"$SENDSPIN_STATUS_OUTPUT\"; case \"$SENDSPIN_STATUS_OUTPUT\" in *\"is running.\"*) exit 0;; *) exit 1;; esac;;\n"
            "  precheck) echo \"$SENDSPIN_PRECHECK_REASON\"; [ -z \"$SENDSPIN_PRECHECK_REASON\" ] || exit 1; exit 0;;\n"
            "  player-status) printf 'state: connected\noutput delay: 200 ms\n'; exit 0;;\n"
            "esac\n"
            "exit 0\n"
        )
        self.service.chmod(0o755)
        self.nc_calls = self.root / "nc-calls"
        self.stub_nc = self.root / "stub-nc"
        self.stub_nc.write_text(
            "#!/bin/sh\n"
            'echo "$*" >> "$SENDSPIN_NC_CALLS"\n'
            "exit \"$SENDSPIN_NC_STATUS\"\n"
        )
        self.stub_nc.chmod(0o755)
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
                "SENDSPIN_PRECHECK_REASON": "",
                "SENDSPIN_STATUS_OUTPUT": "Sendspin is not running.",
                "SENDSPIN_VERSION_FILE": str(self.root / "version"),
                "SENDSPIN_WATCHDOG_STATE_FILE": str(self.root / "watchdog.state"),
                "SENDSPIN_NC_COMMAND": str(self.stub_nc),
                "SENDSPIN_NC_STATUS": "0",
                "SENDSPIN_NC_CALLS": str(self.nc_calls),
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
            "OUTPUT_DELAY_MS": "0",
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
        config = self.state / "sendspin-cli.conf"
        config.write_text(config.read_text().replace(
            "buffer-ms = 150", 'buffer-ms = " onfocus="alert(1)',
        ))

        result = self.run_cgi()

        self.assertNotIn('value="" onfocus=', result.stdout)
        self.assertIn('name="BUFFER_MS" min="10" max="2000" value="&quot;', result.stdout)

    def test_save_writes_configuration_and_restarts_when_enabled(self):
        result = self.run_cgi(self.save_query(
            NAME="Office", SERVER="ma.local:8927", AUDIO_DEVICE="equal",
        ))

        config = (self.state / "sendspin-cli.conf").read_text()
        self.assertIn('name = Office', config)
        self.assertIn('server = ma.local:8927', config)
        self.assertIn('output = equal', config)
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
        self.assertIn('name = Office', (self.state / "sendspin-cli.conf").read_text())

    def test_query_value_is_never_evaluated_as_shell(self):
        marker = self.root / "owned"
        malicious_name = f"$(touch {marker})"

        self.run_cgi(self.save_query(NAME=malicious_name))

        self.assertFalse(marker.exists())
        self.assertIn(f'name = {malicious_name}', (self.state / "sendspin-cli.conf").read_text())

    def test_invalid_save_reports_error_without_replacing_config(self):
        self.run_cgi(self.save_query(NAME="Before", ENABLED="no"))
        before = (self.state / "sendspin-cli.conf").read_bytes()

        result = self.run_cgi(self.save_query(NAME="After", CODEC="bogus"), check=False)

        self.assertEqual(result.returncode, 0)
        self.assertIn("codec", result.stdout.lower())
        self.assertEqual((self.state / "sendspin-cli.conf").read_bytes(), before)

    def test_get_request_cannot_mutate_configuration(self):
        result = self.run_cgi(self.save_query(NAME="Cross Site"), method="GET")

        self.assertFalse((self.state / "sendspin-cli.conf").exists())
        self.assertEqual(self.service_calls.read_text().strip(), "devices\nstatus\nplayer-status\nprecheck\nsecurity-status")
        self.assertNotIn("configuration saved", result.stdout.lower())

    def test_post_with_invalid_csrf_token_is_rejected(self):
        query = self.save_query(NAME="Cross Site").replace("CSRF_TOKEN=", "CSRF_TOKEN=bad")

        result = self.run_cgi(query)

        self.assertFalse((self.state / "sendspin-cli.conf").exists())
        self.assertEqual(self.service_calls.read_text().strip(), "devices\nstatus\nplayer-status\nprecheck\nsecurity-status")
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

    def test_pairing_token_is_explicit_escaped_post_output_with_no_store_header(self):
        result = self.run_cgi(self.save_query(ACTION="Pairing token"))

        self.assertIn("pairing-token", self.service_calls.read_text().splitlines())
        self.assertIn("TOKEN&lt;private&gt;&amp;", result.stdout)
        self.assertNotIn("TOKEN<private>&", result.stdout)
        self.assertTrue(result.stdout.startswith("Cache-Control: no-store\n"))
        self.assertIn("device&lt;id&gt;", result.stdout)
        subsequent = self.run_cgi()
        self.assertNotIn("TOKEN&lt;private&gt;&amp;", subsequent.stdout)
        self.assertFalse((self.state / "enabled").exists())

    def test_pairing_code_is_shown_only_on_request_with_no_store_header(self):
        result = self.run_cgi(self.save_query(ACTION="Show pairing code"))

        self.assertIn('value="Show pairing code"', result.stdout)
        self.assertIn("Pairing code: <code>012345</code>", result.stdout)
        self.assertTrue(result.stdout.startswith("Cache-Control: no-store\n"))
        self.assertIn("Music Assistant", result.stdout)
        calls = self.service_calls.read_text().splitlines()
        self.assertIn("pairing-code", calls)
        self.assertNotIn("restart", calls)
        self.assertNotIn("stop", calls)
        subsequent = self.run_cgi()
        self.assertNotIn("012345", subsequent.stdout)
        self.assertFalse((self.state / "enabled").exists())

    def test_pairing_status_post_is_protected_and_not_cached(self):
        self.env["SENDSPIN_PAIRING_SNAPSHOT"] = '{"state":"active","code":"012345","trust":"unpaired"}'
        reply = self.run_cgi(self.save_query(ACTION="Pairing status"))
        head, body = reply.stdout.split("\n\n", 1)
        self.assertIn("Cache-Control: no-store", head)
        self.assertIn("Content-Type: application/json", head)
        self.assertEqual(json.loads(body), {"state": "active", "code": "012345", "trust": "unpaired"})
        self.assertEqual(self.service_calls.read_text().splitlines(), ["pairing-status"])
        self.service_calls.unlink()
        invalid = self.run_cgi(self.save_query(ACTION="Pairing status", CSRF_TOKEN="bad"))
        self.assertNotIn("012345", invalid.stdout)
        self.assertFalse(self.service_calls.exists())
        self.env["SENDSPIN_PAIRING_CODE_STATUS"] = "7"
        failed = self.run_cgi(self.save_query(ACTION="Pairing status"))
        self.assertNotIn("012345", failed.stdout)
        self.assertEqual(json.loads(failed.stdout.split("\n\n", 1)[1])["state"], "unavailable")

    def test_pairing_status_get_never_reveals_code(self):
        self.env["SENDSPIN_PAIRING_SNAPSHOT"] = '{"state":"active","code":"012345","trust":"unpaired"}'
        page = self.run_cgi(self.save_query(ACTION="Pairing status"), method="GET")
        self.assertNotIn("012345", page.stdout)
        self.assertNotIn("pairing-status", self.service_calls.read_text().splitlines())
        self.assertIn('id="pairing-guide"', page.stdout)
        self.assertIn('src="/js/pcp-sendspin-pairing.js"', page.stdout)

    def test_pairing_code_explains_when_to_start_pairing_or_the_player(self):
        self.env["SENDSPIN_PAIRING_CODE"] = ""

        inactive = self.run_cgi(self.save_query(ACTION="Show pairing code"))

        self.assertIn("Start pairing in Music Assistant", inactive.stdout)
        self.assertNotIn("Pairing code: <code>", inactive.stdout)
        self.env["SENDSPIN_PAIRING_CODE_STATUS"] = "3"

        stopped = self.run_cgi(self.save_query(ACTION="Show pairing code"))

        self.assertIn("Player is stopped", stopped.stdout)
        self.assertIn('class="error"', stopped.stdout)
        self.assertNotIn("Pairing code: <code>", stopped.stdout)

    def test_failed_pairing_code_request_does_not_display_partial_output(self):
        self.env["SENDSPIN_PAIRING_CODE_STATUS"] = "7"

        result = self.run_cgi(self.save_query(ACTION="Show pairing code"))

        self.assertIn("pairing-code", self.service_calls.read_text().splitlines())
        self.assertIn('class="error"', result.stdout)
        self.assertNotIn("012345", result.stdout)

    def test_pairing_actions_require_post_and_csrf_and_get_never_reveals_token(self):
        actions = {"Pairing token": "pairing-token", "Reset pairings": "reset-pairings",
                   "Require pairing": "require-pairing", "Allow unpaired": "allow-unpaired",
                   "Show pairing code": "pairing-code"}
        for action, command in actions.items():
            with self.subTest(action=action):
                query = self.save_query(ACTION=action)
                self.service_calls.unlink(missing_ok=True)
                get = self.run_cgi(query, method="GET")
                self.assertNotIn(command, self.service_calls.read_text().splitlines())
                self.assertNotIn("TOKEN&lt;private&gt;&amp;", get.stdout)
                self.assertNotIn("012345", get.stdout)
                invalid = self.run_cgi(self.save_query(ACTION=action, CSRF_TOKEN="bad"))
                self.assertNotIn(command, self.service_calls.read_text().splitlines())
                self.assertNotIn("TOKEN&lt;private&gt;&amp;", invalid.stdout)
                self.assertNotIn("012345", invalid.stdout)
                self.run_cgi(query)
                self.assertIn(command, self.service_calls.read_text().splitlines())

    def test_failed_token_command_does_not_display_partial_secret_output(self):
        self.env["SENDSPIN_SECURITY_STATUS"] = "7"

        result = self.run_cgi(self.save_query(ACTION="Pairing token"))

        self.assertIn("pairing-token", self.service_calls.read_text().splitlines())
        self.assertIn('class="error"', result.stdout)
        self.assertNotIn("TOKEN&lt;private&gt;&amp;", result.stdout)

    def test_status_panel_renders_readonly_rows(self):
        result = self.run_cgi()

        self.assertIn("<legend>Sendspin Status</legend>", result.stdout)
        self.assertIn("Sendspin is not running.", result.stdout)
        self.assertIn("Enabled after boot", result.stdout)
        self.assertIn("Startup readiness", result.stdout)
        self.assertIn("ready", result.stdout)
        self.assertIn("Player version", result.stdout)
        self.assertIn("unknown", result.stdout)
        self.assertIn("Player name", result.stdout)
        self.assertIn("Server", result.stdout)
        self.assertIn("mDNS discovery", result.stdout)

    def test_status_panel_shows_stamped_version(self):
        self.env["SENDSPIN_VERSION_FILE"] = str(self.root / "version")
        Path(self.root / "version").write_text("v0.1.1-pcp-test.1\n")

        result = self.run_cgi()

        self.assertIn("v0.1.1-pcp-test.1", result.stdout)

    def test_status_panel_escapes_service_and_precheck_output(self):
        self.env["SENDSPIN_PRECHECK_REASON"] = 'Squeezelite <b>enabled</b> & running'

        result = self.run_cgi()

        self.assertIn("Squeezelite &lt;b&gt;enabled&lt;/b&gt; &amp; running", result.stdout)
        self.assertNotIn("<b>enabled</b>", result.stdout)

    def test_status_panel_reports_enabled_state(self):
        subprocess.run(
            [str(CONFIG_TOOL), "set", "yes", "Kitchen", "", "", "flac", "150", "0", "48000", "16"],
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        )

        result = self.run_cgi()

        self.assertRegex(result.stdout, r"Enabled after boot.*yes")
        self.assertIn("Kitchen", result.stdout)

    def test_status_panel_shows_watchdog_last_event(self):
        state = self.root / "watchdog.state"
        state.write_text(
            "attempts=3\n"
            "failures=1\n"
            "last_event=2026-09-22 10:11:12\n"
            "last_outcome=recovered\n"
        )

        result = self.run_cgi()

        self.assertIn("2026-09-22 10:11:12", result.stdout)
        self.assertIn("recovered", result.stdout)

    def test_status_panel_escapes_watchdog_state_values(self):
        state = self.root / "watchdog.state"
        state.write_text(
            "attempts=1\n"
            "failures=0\n"
            "last_event=<script>alert(1)</script>\n"
            "last_outcome=recovered\n"
        )

        result = self.run_cgi()

        self.assertIn("&lt;script&gt;", result.stdout)
        self.assertNotIn("<script>", result.stdout)

    def test_status_panel_reports_no_watchdog_events_when_state_file_missing(self):
        result = self.run_cgi()

        self.assertIn("no events since boot", result.stdout)

    def test_status_panel_reports_reachable_server(self):
        subprocess.run(
            [str(CONFIG_TOOL), "set", "no", "Kitchen", "ma.local:8927", "", "flac", "150", "0", "48000", "16"],
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        )

        result = self.run_cgi()

        self.assertIn("reachable", result.stdout)
        self.assertEqual(self.nc_calls.read_text().strip(), "-z -w 2 ma.local 8927")

    def test_status_panel_reports_unreachable_server(self):
        self.env["SENDSPIN_NC_STATUS"] = "1"
        subprocess.run(
            [str(CONFIG_TOOL), "set", "no", "Kitchen", "ma.local:8927", "", "flac", "150", "0", "48000", "16"],
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        )

        result = self.run_cgi()

        self.assertIn("unreachable", result.stdout)

    def test_status_panel_skips_check_for_empty_or_malformed_server(self):
        self.nc_calls.unlink(missing_ok=True)
        subprocess.run(
            [str(CONFIG_TOOL), "set", "no", "Kitchen", "", "", "flac", "150", "0", "48000", "16"],
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        )
        empty_result = self.run_cgi()
        self.assertIn("not checked", empty_result.stdout)
        self.assertFalse(self.nc_calls.exists())

        subprocess.run(
            [str(CONFIG_TOOL), "set", "no", "Kitchen", "just-a-host", "", "flac", "150", "0", "48000", "16"],
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        )
        malformed_result = self.run_cgi()
        self.assertIn("not checked", malformed_result.stdout)
        self.assertFalse(self.nc_calls.exists())

        subprocess.run(
            [str(CONFIG_TOOL), "set", "no", "Kitchen", "a:b:c", "", "flac", "150", "0", "48000", "16"],
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        )
        multicolo_result = self.run_cgi()
        self.assertIn("not checked", multicolo_result.stdout)
        self.assertFalse(self.nc_calls.exists())

    def test_checklist_hidden_when_every_step_is_done(self):
        self.env["SENDSPIN_DEVICE_OUTPUT"] = (
            "sendspin-audio-devices-v1\n"
            "0\tequal\tALSA+Equalizer\n"
        )
        self.env["SENDSPIN_STATUS_OUTPUT"] = "Sendspin is running. PID=123"
        subprocess.run(
            [str(CONFIG_TOOL), "set", "yes", "Kitchen", "", "equal", "flac", "150", "0", "48000", "16"],
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        )

        result = self.run_cgi()

        self.assertNotIn("Getting Started", result.stdout)

    def test_checklist_guides_to_squeezelite_page_when_conflicted(self):
        self.env["SENDSPIN_PRECHECK_REASON"] = "Squeezelite is enabled or still running"

        result = self.run_cgi()

        self.assertIn("Getting Started", result.stdout)
        self.assertIn('href="squeezelite.cgi"', result.stdout)
        self.assertIn("Squeezelite", result.stdout)

    def test_checklist_enable_step_carries_current_config_values(self):
        subprocess.run(
            [str(CONFIG_TOOL), "set", "no", 'Kitchen <Loud> & "Big"', "ma.local:8927", "equal", "flac", "150", "0", "48000", "16"],
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        )

        result = self.run_cgi()

        section = result.stdout.split("Getting Started")[1].split("Sendspin Settings")[0]
        self.assertIn('name="ENABLED" value="yes" checked', section)
        self.assertIn(
            'name="NAME" value="Kitchen &lt;Loud&gt; &amp; &quot;Big&quot;"',
            section,
        )
        self.assertIn('name="SERVER" value="ma.local:8927"', section)
        self.assertIn('name="AUDIO_DEVICE" value="equal"', section)
        self.assertIn('name="CODEC" value="flac"', section)
        self.assertIn('value="Save"', section)
        self.assertIn('name="CSRF_TOKEN"', section)

    def test_checklist_device_step_lists_available_devices_when_saved_is_missing(self):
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

        self.assertIn("Getting Started", result.stdout)
        self.assertIn('name="AUDIO_DEVICE"', result.stdout)
        self.assertIn('<option value="equal"', result.stdout)
        self.assertIn('name="NAME" value="Kitchen"', result.stdout)

    def test_checklist_start_step_when_enabled_but_not_running(self):
        subprocess.run(
            [str(CONFIG_TOOL), "set", "yes", "Kitchen", "", "equal", "flac", "150", "0", "48000", "16"],
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        )
        self.env["SENDSPIN_DEVICE_OUTPUT"] = (
            "sendspin-audio-devices-v1\n"
            "0\tequal\tALSA+Equalizer\n"
        )

        result = self.run_cgi()

        self.assertIn("Getting Started", result.stdout)
        self.assertIn('name="ACTION" value="Start"', result.stdout)
        self.assertNotIn('name="ENABLED"', result.stdout.split("Getting Started")[1].split("Sendspin Settings")[0])


if __name__ == "__main__":
    unittest.main()
