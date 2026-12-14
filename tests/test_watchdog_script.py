import os
import subprocess
import tempfile
import unittest
from pathlib import Path


WATCHDOG = (
    Path(__file__).resolve().parents[1]
    / "overlay/runtime/usr/local/bin/pcp-sendspin-watchdog"
)


class SendspinWatchdogTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        self.state = self.root / "state"
        self.state.mkdir()
        self.enabled = self.state / "enabled"
        self.stop_marker = self.root / "stopped.marker"
        self.state_file = self.root / "watchdog.state"
        self.logfile = self.root / "watchdog.log"
        self.sleep_calls = self.root / "sleep-calls.log"
        self.service_calls_file = self.root / "service-calls.log"
        self.service = self.root / "stub-sendspin"
        self.service.write_text(
            "#!/bin/sh\n"
            'echo "$*" >> "$SENDSPIN_TEST_SERVICE_CALLS"\n'
            "action=${1:-}\n"
            "case \"$action\" in\n"
            "    precheck)\n"
            "        if [ -n \"${SENDSPIN_TEST_PRECHECK_REASON:-}\" ]; then\n"
            "            echo \"$SENDSPIN_TEST_PRECHECK_REASON\"\n"
            "            exit 1\n"
            "        fi\n"
            "        exit 0\n"
            "        ;;\n"
            "    status)\n"
            "        exit \"$SENDSPIN_TEST_STATUS_STATUS\"\n"
            "        ;;\n"
            "    start)\n"
            "        exit \"$SENDSPIN_TEST_START_STATUS\"\n"
            "        ;;\n"
            "esac\n"
            "exit 0\n"
        )
        self.service.chmod(0o755)
        self.sleep_stub = self.root / "stub-sleep"
        self.sleep_stub.write_text(
            "#!/bin/sh\n"
            'echo "$*" >> "$SENDSPIN_TEST_SLEEP_CALLS"\n'
            "exit 0\n"
        )
        self.sleep_stub.chmod(0o755)
        self.env = os.environ.copy()
        self.env.update(
            {
                "SENDSPIN_SERVICE": str(self.service),
                "SENDSPIN_STATE_DIR": str(self.state),
                "SENDSPIN_STOP_MARKER": str(self.stop_marker),
                "SENDSPIN_WATCHDOG_STATE_FILE": str(self.state_file),
                "SENDSPIN_LOGFILE": str(self.logfile),
                "SENDSPIN_SLEEP_COMMAND": str(self.sleep_stub),
                "SENDSPIN_TEST_SERVICE_CALLS": str(self.service_calls_file),
                "SENDSPIN_TEST_SLEEP_CALLS": str(self.sleep_calls),
                "SENDSPIN_WATCHDOG_TICKS": "1",
            }
        )

    def tearDown(self):
        self.tempdir.cleanup()

    def run_watchdog(self, check=True):
        return subprocess.run(
            [str(WATCHDOG)], env=self.env, text=True, capture_output=True, check=check
        )

    def service_calls(self):
        if not self.service_calls_file.exists():
            return []
        return [
            line
            for line in self.service_calls_file.read_text().splitlines()
            if line.strip()
        ]

    def sleep_durations(self):
        if not self.sleep_calls.exists():
            return []
        return [
            line
            for line in self.sleep_calls.read_text().splitlines()
            if line.strip()
        ]

    def test_exits_immediately_when_sendspin_is_disabled(self):
        result = self.run_watchdog()

        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.service_calls(), [])
        self.assertEqual(self.sleep_durations(), [])
        self.assertFalse(self.logfile.exists())

    def test_writes_no_state_file_when_player_runs_healthy(self):
        self.enabled.touch()
        self.env["SENDSPIN_TEST_STATUS_STATUS"] = "0"

        self.run_watchdog()

        self.assertFalse(self.state_file.exists())

    def test_records_failed_restart_event(self):
        self.enabled.touch()
        self.env["SENDSPIN_TEST_STATUS_STATUS"] = "1"
        self.env["SENDSPIN_TEST_START_STATUS"] = "1"
        self.env["SENDSPIN_WATCHDOG_TICKS"] = "2"

        self.run_watchdog()

        self.assertTrue(self.state_file.exists())
        content = self.state_file.read_text()
        self.assertIn("attempts=2\n", content)
        self.assertIn("failures=2\n", content)
        self.assertIn("last_outcome=failed\n", content)
        self.assertRegex(content, r"last_event=\d{4}-\d{2}-\d{2} ")

    def test_records_recovered_event_with_zero_failures(self):
        self.enabled.touch()
        self.env["SENDSPIN_WATCHDOG_BACKOFF_BASE"] = "10"
        start_counter = self.root / "start-counter"
        start_counter.write_text("0")
        self.env["SENDSPIN_TEST_START_COUNTER"] = str(start_counter)
        service = self.root / "stub-sendspin-recover"
        service.write_text(
            "#!/bin/sh\n"
            'echo "$*" >> "$SENDSPIN_TEST_SERVICE_CALLS"\n'
            "action=${1:-}\n"
            "case \"$action\" in\n"
            "    precheck) exit 0 ;;\n"
            "    status)\n"
            "        [ \"$(cat \"$SENDSPIN_TEST_START_COUNTER\")\" -ge 2 ] && exit 0\n"
            "        exit 1\n"
            "        ;;\n"
            "    start)\n"
            "        count=$(cat \"$SENDSPIN_TEST_START_COUNTER\")\n"
            "        count=$((count + 1))\n"
            "        echo \"$count\" > \"$SENDSPIN_TEST_START_COUNTER\"\n"
            "        [ \"$count\" -ge 2 ] && exit 0\n"
            "        exit 1\n"
            "        ;;\n"
            "esac\n"
            "exit 0\n"
        )
        service.chmod(0o755)
        self.env["SENDSPIN_SERVICE"] = str(service)
        self.env["SENDSPIN_WATCHDOG_TICKS"] = "2"

        self.run_watchdog()

        content = self.state_file.read_text()
        self.assertIn("attempts=2\n", content)
        self.assertIn("failures=0\n", content)
        self.assertIn("last_outcome=recovered\n", content)

    def test_records_gave_up_event(self):
        self.enabled.touch()
        self.env["SENDSPIN_TEST_STATUS_STATUS"] = "1"
        self.env["SENDSPIN_TEST_START_STATUS"] = "1"
        self.env["SENDSPIN_WATCHDOG_MAX_FAILURES"] = "2"
        self.env["SENDSPIN_WATCHDOG_BACKOFF_BASE"] = "10"
        self.env["SENDSPIN_WATCHDOG_TICKS"] = "5"

        self.run_watchdog(check=False)

        self.assertIn("last_outcome=gaveup\n", self.state_file.read_text())

    def test_does_not_restart_while_stop_marker_is_present(self):
        self.enabled.touch()
        self.stop_marker.write_text("")

        result = self.run_watchdog()

        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.service_calls(), [])
        self.assertEqual(self.sleep_durations(), ["15"])

    def test_restarts_dead_player_and_clears_failures(self):
        self.enabled.touch()
        # First status check reports the player dead; after the restart the
        # second status check reports it running through the call counter.
        status_counter = self.root / "status-counter"
        status_counter.write_text("0")
        self.env["SENDSPIN_TEST_STATUS_COUNTER"] = str(status_counter)
        service = self.root / "stub-sendspin-stateful"
        service.write_text(
            "#!/bin/sh\n"
            'echo "$*" >> "$SENDSPIN_TEST_SERVICE_CALLS"\n'
            "action=${1:-}\n"
            "case \"$action\" in\n"
            "    precheck) exit 0 ;;\n"
            "    status)\n"
            "        count=$(cat \"$SENDSPIN_TEST_STATUS_COUNTER\")\n"
            "        count=$((count + 1))\n"
            "        echo \"$count\" > \"$SENDSPIN_TEST_STATUS_COUNTER\"\n"
            "        [ \"$count\" -ge 2 ] && exit 0\n"
            "        exit 1\n"
            "        ;;\n"
            "    start) exit 0 ;;\n"
            "esac\n"
            "exit 0\n"
        )
        service.chmod(0o755)
        self.env["SENDSPIN_SERVICE"] = str(service)
        self.env["SENDSPIN_WATCHDOG_TICKS"] = "1"

        result = self.run_watchdog()

        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.service_calls(), ["precheck", "status", "start", "status"])
        self.assertEqual(self.sleep_durations(), ["15"])
        self.assertFalse(self.logfile.exists())

    def test_gives_up_after_consecutive_failed_restarts(self):
        self.enabled.touch()
        self.env["SENDSPIN_TEST_STATUS_STATUS"] = "1"
        self.env["SENDSPIN_TEST_START_STATUS"] = "1"
        self.env["SENDSPIN_WATCHDOG_MAX_FAILURES"] = "3"
        self.env["SENDSPIN_WATCHDOG_BACKOFF_BASE"] = "10"
        self.env["SENDSPIN_WATCHDOG_TICKS"] = "5"
        giveup_marker = self.root / "giveup.marker"
        self.env["SENDSPIN_WATCHDOG_GIVEUP_MARKER"] = str(giveup_marker)

        result = self.run_watchdog(check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.sleep_durations(), ["10", "20"])
        log = self.logfile.read_text()
        self.assertIn("giving up", log)
        self.assertIn("restart attempt", log)
        self.assertTrue(giveup_marker.exists())

    def test_clears_give_up_marker_once_the_player_is_running(self):
        self.enabled.touch()
        self.env["SENDSPIN_TEST_STATUS_STATUS"] = "0"
        giveup_marker = self.root / "giveup.marker"
        giveup_marker.write_text("")
        self.env["SENDSPIN_WATCHDOG_GIVEUP_MARKER"] = str(giveup_marker)

        result = self.run_watchdog()

        self.assertEqual(result.returncode, 0)
        self.assertFalse(giveup_marker.exists())

    def test_logs_recovery_after_failed_restarts(self):
        self.enabled.touch()
        self.env["SENDSPIN_WATCHDOG_BACKOFF_BASE"] = "10"
        self.env["SENDSPIN_TEST_STATUS_STATUS"] = "1"
        self.env["SENDSPIN_TEST_START_STATUS"] = "1"
        start_counter = self.root / "start-counter"
        start_counter.write_text("0")
        self.env["SENDSPIN_TEST_START_COUNTER"] = str(start_counter)
        service = self.root / "stub-sendspin-recover"
        service.write_text(
            "#!/bin/sh\n"
            'echo "$*" >> "$SENDSPIN_TEST_SERVICE_CALLS"\n'
            "action=${1:-}\n"
            "case \"$action\" in\n"
            "    precheck) exit 0 ;;\n"
            "    status)\n"
            "        [ \"$(cat \"$SENDSPIN_TEST_START_COUNTER\")\" -ge 3 ] && exit 0\n"
            "        exit 1\n"
            "        ;;\n"
            "    start)\n"
            "        count=$(cat \"$SENDSPIN_TEST_START_COUNTER\")\n"
            "        count=$((count + 1))\n"
            "        echo \"$count\" > \"$SENDSPIN_TEST_START_COUNTER\"\n"
            "        [ \"$count\" -ge 3 ] && exit 0\n"
            "        exit 1\n"
            "        ;;\n"
            "esac\n"
            "exit 0\n"
        )
        service.chmod(0o755)
        self.env["SENDSPIN_SERVICE"] = str(service)
        self.env["SENDSPIN_WATCHDOG_TICKS"] = "3"
        giveup_marker = self.root / "giveup.marker"
        giveup_marker.write_text("")
        self.env["SENDSPIN_WATCHDOG_GIVEUP_MARKER"] = str(giveup_marker)

        result = self.run_watchdog()

        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.sleep_durations(), ["10", "20", "15"])
        log = self.logfile.read_text()
        self.assertIn("recovered after 2", log)
        self.assertFalse(giveup_marker.exists())

    def test_skips_restart_when_precheck_fails_and_logs_reason_once(self):
        self.enabled.touch()
        self.env["SENDSPIN_TEST_PRECHECK_REASON"] = "Squeezelite is enabled or still running"
        self.env["SENDSPIN_WATCHDOG_TICKS"] = "3"

        result = self.run_watchdog()

        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.service_calls(), ["precheck", "precheck", "precheck"])
        self.assertEqual(self.sleep_durations(), ["15", "15", "15"])
        log_lines = [
            line
            for line in self.logfile.read_text().splitlines()
            if "Squeezelite" in line
        ]
        self.assertEqual(len(log_lines), 1)

    def test_logs_only_the_first_precheck_reason_line(self):
        self.enabled.touch()
        self.env["SENDSPIN_TEST_PRECHECK_REASON"] = (
            "Squeezelite is enabled or still running\nsecond detail line"
        )
        self.env["SENDSPIN_WATCHDOG_TICKS"] = "1"

        result = self.run_watchdog()

        self.assertEqual(result.returncode, 0)
        log = self.logfile.read_text()
        self.assertIn("Squeezelite is enabled or still running", log)
        self.assertNotIn("second detail line", log)


if __name__ == "__main__":
    unittest.main()
