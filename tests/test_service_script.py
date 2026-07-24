import os
from pathlib import Path
import signal
import subprocess
import tempfile
import unittest


SERVICE = (
    Path(__file__).resolve().parents[1]
    / "overlay/runtime/usr/local/etc/init.d/sendspin"
)


class SendspinServiceTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        self.state = self.root / "state"
        self.state.mkdir()
        self.config = self.state / "player.yaml"
        self.config.write_text('name: "Test"\ndaemon: true\n')
        self.daemon = self.root / "sendspin-player"
        self.daemon.symlink_to("/bin/sleep")
        self.pcp_config = self.root / "pcp.cfg"
        self.pcp_config.write_text('SQUEEZELITE="no"\n')
        self.squeezelite_pidfile = self.root / "squeezelite.pid"
        self.pidfile = self.root / "sendspin.pid"
        self.logfile = self.root / "sendspin.log"
        self.calls = self.root / "calls.log"
        self.fake_ssd = self.root / "start-stop-daemon"
        self.fake_ssd.write_text(
            "#!/bin/sh\n"
            "echo \"$*\" >> \"$FAKE_SSD_CALLS\"\n"
            "pidfile= mode=\n"
            "while [ $# -gt 0 ]; do\n"
            "  case \"$1\" in --start) mode=start;; --stop) mode=stop;; esac\n"
            "  if [ \"$1\" = -p ]; then shift; pidfile=$1; fi\n"
            "  shift\n"
            "done\n"
            "if [ \"$mode\" = start ]; then /bin/sleep 30 </dev/null >/dev/null 2>&1 & echo $! > \"$pidfile\"; exit 0; fi\n"
            "if [ \"$mode\" = stop ]; then\n"
            "  [ \"${SENDSPIN_TEST_FAIL_STOP:-0}\" = 1 ] && exit 1\n"
            "  pid=$(cat \"$pidfile\" 2>/dev/null || true)\n"
            "  [ -n \"$pid\" ] && kill \"$pid\" 2>/dev/null || true\n"
            "  exit 0\n"
            "fi\n"
        )
        self.fake_ssd.chmod(0o755)
        self.env = os.environ.copy()
        self.env.update(
            {
                "SENDSPIN_STATE_DIR": str(self.state),
                "SENDSPIN_DAEMON": str(self.daemon),
                "SENDSPIN_PCP_CONFIG": str(self.pcp_config),
                "SENDSPIN_SQUEEZELITE_PIDFILE": str(self.squeezelite_pidfile),
                "SENDSPIN_PIDFILE": str(self.pidfile),
                "SENDSPIN_LOGFILE": str(self.logfile),
                "SENDSPIN_START_STOP_DAEMON": str(self.fake_ssd),
                "SENDSPIN_RUNNER": str(self.daemon),
                "SENDSPIN_RUN_AS": "tc:staff",
                "SENDSPIN_CHOWN": "/bin/true",
                "SENDSPIN_START_WAIT": "0",
                "FAKE_SSD_CALLS": str(self.calls),
            }
        )

    def tearDown(self):
        if self.pidfile.exists():
            try:
                os.kill(int(self.pidfile.read_text().strip()), signal.SIGKILL)
            except (ProcessLookupError, ValueError):
                pass
        self.tempdir.cleanup()

    def run_service(self, action, check=True):
        return subprocess.run(
            [str(SERVICE), action],
            env=self.env,
            text=True,
            capture_output=True,
            check=check,
        )

    def test_boot_is_quiet_success_when_disabled(self):
        result = self.run_service("boot")

        self.assertEqual(result.returncode, 0)
        self.assertIn("disabled", result.stdout.lower())
        self.assertFalse(self.calls.exists())

    def test_enabled_service_refuses_squeezelite_conflict(self):
        (self.state / "enabled").touch()
        self.pcp_config.write_text('SQUEEZELITE="yes"\n')

        result = self.run_service("start", check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("squeezelite", result.stderr.lower())
        self.assertFalse(self.calls.exists())

    def test_enabled_service_refuses_a_still_running_squeezelite(self):
        (self.state / "enabled").touch()
        self.squeezelite_pidfile.write_text(str(os.getpid()))

        result = self.run_service("start", check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("squeezelite", result.stderr.lower())
        self.assertFalse(self.calls.exists())

    def test_start_uses_pidfile_runner_and_persistent_config(self):
        (self.state / "enabled").touch()

        result = self.run_service("start")

        self.assertIn("starting", result.stdout.lower())
        call = self.calls.read_text()
        self.assertIn("--start", call)
        self.assertIn(f"-p {self.pidfile}", call)
        self.assertIn(f"--exec {self.daemon}", call)
        self.assertIn("-c tc:staff", call)
        self.assertIn(f"--config {self.config}", call)

    def test_start_fails_when_player_or_config_is_missing(self):
        (self.state / "enabled").touch()
        self.config.unlink()
        missing_config = self.run_service("start", check=False)
        self.config.write_text('name: "Test"\n')
        self.daemon.unlink()
        missing_daemon = self.run_service("start", check=False)

        self.assertNotEqual(missing_config.returncode, 0)
        self.assertIn("configuration", missing_config.stderr.lower())
        self.assertNotEqual(missing_daemon.returncode, 0)
        self.assertIn("binary", missing_daemon.stderr.lower())

    def test_stop_is_idempotent_without_pidfile(self):
        result = self.run_service("stop")

        self.assertEqual(result.returncode, 0)
        self.assertIn("not running", result.stdout.lower())
        self.assertFalse(self.calls.exists())

    def test_stale_pid_is_not_killed_when_executable_does_not_match(self):
        victim = subprocess.Popen(["/bin/sh", "-c", "exec /bin/sleep 30"])
        def cleanup_victim():
            if victim.poll() is None:
                victim.kill()
            victim.wait()
        self.addCleanup(cleanup_victim)
        self.daemon.unlink()
        self.daemon.write_text("#!/bin/sh\nexit 0\n")
        self.daemon.chmod(0o755)
        self.pidfile.write_text(f"{victim.pid}\n")

        result = self.run_service("stop")

        self.assertEqual(result.returncode, 0)
        self.assertIsNone(victim.poll())
        self.assertFalse(self.pidfile.exists())
        self.assertFalse(self.calls.exists())

    def test_stop_failure_preserves_pidfile(self):
        (self.state / "enabled").touch()
        self.run_service("start")
        self.env["SENDSPIN_TEST_FAIL_STOP"] = "1"

        result = self.run_service("stop", check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(self.pidfile.exists())
        self.assertIn("-s TERM", self.calls.read_text())

    def test_start_rotates_oversized_log(self):
        (self.state / "enabled").touch()
        self.logfile.write_bytes(b"x" * 32)
        self.env["SENDSPIN_LOG_MAX_BYTES"] = "16"

        self.run_service("start")

        self.assertEqual(Path(f"{self.logfile}.1").read_bytes(), b"x" * 32)


if __name__ == "__main__":
    unittest.main()
