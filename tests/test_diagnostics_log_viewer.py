import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest


PROJECT = Path(__file__).resolve().parents[1]
VIEWER = PROJECT / "overlay/bootstrap/usr/local/bin/pcp-sendspin-log-view"


class DiagnosticsLogViewerTests(unittest.TestCase):
    def run_viewer(self, logfile: Path, *arguments: str):
        source = VIEWER.read_text()
        anchor = 'LOGFILE="/var/log/sendspin-player.log"'
        self.assertEqual(source.count(anchor), 1)
        test_source = source.replace(
            anchor,
            f"LOGFILE={shlex.quote(str(logfile))}",
        )
        test_viewer = logfile.parent / "pcp-sendspin-log-view.test"
        test_viewer.write_text(test_source)
        busybox = os.environ.get("PCP_TEST_BUSYBOX")
        command = (
            [busybox, "ash", test_viewer, *arguments]
            if busybox
            else ["/bin/sh", test_viewer, *arguments]
        )
        return subprocess.run(
            command,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_html_escapes_player_log_content_before_textarea_rendering(self):
        with tempfile.TemporaryDirectory() as temporary:
            logfile = Path(temporary) / "sendspin-player.log"
            logfile.write_text(
                'normal & <device>\n'
                '</textarea><script>alert("x")</script>\n'
                'quoted "value" and apostrophe \'value\'\n'
            )

            result = self.run_viewer(logfile)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("normal &amp; &lt;device&gt;", result.stdout)
        self.assertIn(
            '&lt;/textarea&gt;&lt;script&gt;alert("x")&lt;/script&gt;',
            result.stdout,
        )
        self.assertNotIn("</textarea>", result.stdout)
        self.assertNotIn("<script>", result.stdout)
        self.assertIn('quoted "value" and apostrophe \'value\'', result.stdout)

    def test_redacts_common_credentials_without_hiding_diagnostic_context(self):
        with tempfile.TemporaryDirectory() as temporary:
            logfile = Path(temporary) / "sendspin-player.log"
            logfile.write_text(
                "connecting wss://alice:supersecret@example.local/sendspin\n"
                "request ?token=token-value&mode=player password=hunter2 "
                "api_key=key-value\n"
                "mixed ?Token=mixed-token&API-Key=mixed-api\n"
                "authorization: bearer mixed-bearer\n"
                '{"Password":"json-password"}\n'
                "access_token: yaml-token\n"
                "Authorization: Bearer bearer-value\n"
            )
            result = self.run_viewer(logfile)

        self.assertEqual(result.returncode, 0, result.stderr)
        for secret in (
            "alice",
            "supersecret",
            "token-value",
            "hunter2",
            "key-value",
            "bearer-value",
            "mixed-token",
            "mixed-api",
            "mixed-bearer",
            "json-password",
            "yaml-token",
        ):
            self.assertNotIn(secret, result.stdout)
        self.assertIn("example.local/sendspin", result.stdout)
        self.assertIn("mode=player", result.stdout)
        self.assertGreaterEqual(result.stdout.count("[REDACTED]"), 10)

    def test_missing_log_is_a_successful_actionable_empty_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            missing = Path(temporary) / "missing.log"
            result = self.run_viewer(missing)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "Sendspin player log is not available.\n")

    def test_empty_log_is_a_successful_actionable_empty_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            logfile = Path(temporary) / "sendspin-player.log"
            logfile.touch()
            result = self.run_viewer(logfile)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "Sendspin player log is empty.\n")

    def test_open_failure_is_a_successful_actionable_empty_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            not_a_log = Path(temporary) / "sendspin-player.log"
            not_a_log.mkdir()
            result = self.run_viewer(not_a_log)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "Sendspin player log is not available.\n")

    def test_bounds_output_to_the_last_64_kib(self):
        with tempfile.TemporaryDirectory() as temporary:
            logfile = Path(temporary) / "sendspin-player.log"
            logfile.write_text("old-prefix\n" + ("A" * 70_000) + "\nrecent-entry\n")
            result = self.run_viewer(logfile)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(
            result.stdout.startswith(
                "[Sendspin player log truncated to the last 65536 bytes.]\n"
            )
        )
        self.assertNotIn("old-prefix", result.stdout)
        self.assertIn("recent-entry", result.stdout)
        self.assertLessEqual(len(result.stdout.encode()), 65_700)

    def test_rejects_path_arguments(self):
        with tempfile.TemporaryDirectory() as temporary:
            logfile = Path(temporary) / "sendspin-player.log"
            logfile.write_text("safe\n")
            result = self.run_viewer(logfile, "/etc/passwd")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("does not accept path arguments", result.stderr)
        self.assertNotIn("root:", result.stdout)


if __name__ == "__main__":
    unittest.main()
