import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time
import unittest


SERVICE = (
    Path(__file__).resolve().parents[1]
    / "overlay/runtime/usr/local/etc/init.d/sendspin"
)
ALSA_HINT_TOOL = (
    Path(__file__).resolve().parents[1]
    / "overlay/runtime/usr/local/bin/pcp-sendspin-alsa-hint"
)
DEVICE_ADAPTER = SERVICE.parents[2] / "share/pcp-sendspin/devices.awk"
CONFIG_TOOL = ALSA_HINT_TOOL.with_name("pcp-sendspin-config")
DEVICE_FIXTURE = (Path(__file__).parent / "fixtures/cpp-devices.txt").read_text()
DEVICE_CATALOG = "sendspin-audio-devices-v1\n0\tfixture\tIsolated%20ALSA%20output\n0\tequal\tALSA%20Equalizer%20fixture\n"


class SendspinServiceTests(unittest.TestCase):
    def test_cpp_mdns_repairs_packaged_descriptor_limit_before_start(self):
        (self.state / "enabled").touch()
        config = self.root / "avahi-daemon.conf"
        config.write_text("[server]\nuse-ipv6=yes\n[rlimits]\nrlimit-nofile=15\n")
        self.env["SENDSPIN_AVAHI_CONFIG"] = str(config)
        self.run_service("start")
        self.assertEqual(config.read_text(), "[server]\nuse-ipv6=yes\n[rlimits]\nrlimit-nofile=64\n")

    def test_cpp_foreground_paths_and_private_state(self):
        (self.state / "enabled").touch()
        legacy = self.state / "security"
        legacy.mkdir()
        (legacy / "identity.json").write_text("keep-go-state")
        self.run_service("start")
        call = self.calls.read_text()
        self.assertIn(f"--config {self.config}", call)
        self.assertIn(f"--state-dir {self.state / 'cpp-state'}", call)
        self.assertIn(f"--control-socket {self.root / 'control/control.sock'}", call)
        self.assertNotIn("--state-file", call)
        self.assertNotIn("--security-dir", call)
        self.assertEqual((self.state / "cpp-state").stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.root / "control").stat().st_mode & 0o777, 0o700)
        self.assertEqual((legacy / "identity.json").read_text(), "keep-go-state")

    def test_cpp_devices_adapts_captured_output_and_rejects_unknown_rows(self):
        fixture = Path(__file__).parent / "fixtures/cpp-devices.txt"
        self.env["SENDSPIN_TEST_DEVICE_OUTPUT"] = fixture.read_text()
        result = self.run_service("devices")
        self.assertEqual(result.stdout, "sendspin-audio-devices-v1\n0\tfixture\tIsolated%20ALSA%20output\n0\tequal\tALSA%20Equalizer%20fixture\n")
        self.assertIn("-- -l", self.calls.read_text())
        self.assertFalse(self.hint_calls.exists())
        self.assertFalse((self.state / "cpp-state").exists())
        self.env["SENDSPIN_TEST_DEVICE_OUTPUT"] = fixture.read_text().replace("  equal\n", "unknown row\n")
        rejected = self.run_service("devices", check=False)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertEqual(rejected.stdout, "")

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        self.state = self.root / "state"
        self.state.mkdir()
        self.config = self.state / "sendspin-cli.conf"
        self.config.write_text('name = Test\noutput = default\nallow-unpaired = false\n')
        self.daemon = self.root / "sendspin-player"
        self.daemon.symlink_to("/bin/sleep")
        self.pcp_config = self.root / "pcp.cfg"
        self.pcp_config.write_text('SQUEEZELITE="no"\n')
        self.squeezelite_pidfile = self.root / "squeezelite.pid"
        self.pidfile = self.root / "sendspin.pid"
        self.stop_marker = self.root / "sendspin.stopped"
        self.giveup_marker = self.root / "sendspin-watchdog.gave-up"
        self.device_lock = self.root / "sendspin-device-list.lock"
        self.logfile = self.root / "sendspin.log"
        self.calls = self.root / "calls.log"
        self.hint_calls = self.root / "hint-calls.log"
        self.alsa_hint = self.root / "pcp-sendspin-alsa-hint"
        self.alsa_hint.write_text(
            "#!/bin/sh\n"
            "echo called >> \"$SENDSPIN_ALSA_HINT_CALLS\"\n"
        )
        self.alsa_hint.chmod(0o755)
        self.fake_ssd = self.root / "start-stop-daemon"
        self.fake_ssd.write_text(
            "#!/bin/sh\n"
            "echo \"$*\" >> \"$FAKE_SSD_CALLS\"\n"
            "case \"$*\" in *' -- status '*)\n"
            "  printf '%s' \"${SENDSPIN_TEST_PLAYER_STATUS:-}\"; exit \"${SENDSPIN_TEST_STATUS_EXIT:-0}\";;\n"
            "esac\n"
            "case \"$*\" in *--offline-action*|*' -- pair-token '*)\n"
            "  pidfile= previous=\n"
            "  for argument in \"$@\"; do\n"
            "    [ \"$previous\" != -p ] || pidfile=$argument\n"
            "    previous=$argument\n"
            "  done\n"
            "  echo $$ > \"$pidfile\"\n"
            "  while [ \"$1\" != -- ]; do shift; done; shift\n"
            "  exec \"$SENDSPIN_TEST_SECURITY_COMMAND\" \"$@\";;\n"
            "esac\n"
            "case \"$*\" in *' -- -l'*)\n"
            "  device_pidfile= previous=\n"
            "  for argument in \"$@\"; do\n"
            "    if [ \"$previous\" = -p ]; then device_pidfile=$argument; break; fi\n"
            "    previous=$argument\n"
            "  done\n"
            "  [ -z \"$device_pidfile\" ] || echo $$ > \"$device_pidfile\"\n"
            "  if [ -n \"${SENDSPIN_TEST_DEVICE_COMMAND:-}\" ]; then exec \"$SENDSPIN_TEST_DEVICE_COMMAND\"; fi\n"
            "  sleep \"${SENDSPIN_TEST_DEVICE_LIST_DELAY:-0}\"; printf '%s' \"$SENDSPIN_TEST_DEVICE_OUTPUT\"; exit \"${SENDSPIN_TEST_DEVICE_STATUS:-0}\";;\n"
            "esac\n"
            "pidfile= mode= stop_signal=TERM\n"
            "while [ $# -gt 0 ]; do\n"
            "  case \"$1\" in --start) mode=start;; --stop) mode=stop;; esac\n"
            "  if [ \"$1\" = -p ]; then shift; pidfile=$1; fi\n"
            "  if [ \"$1\" = -s ]; then shift; stop_signal=$1; fi\n"
            "  shift\n"
            "done\n"
            "if [ \"$mode\" = start ]; then /bin/sleep 30 </dev/null >/dev/null 2>&1 & echo $! > \"$pidfile\"; exit 0; fi\n"
            "if [ \"$mode\" = stop ]; then\n"
            "  [ \"${SENDSPIN_TEST_FAIL_STOP:-0}\" = 1 ] && exit 1\n"
            "  pid=$(cat \"$pidfile\" 2>/dev/null || true)\n"
            "  [ -n \"$pid\" ] && kill -\"$stop_signal\" \"$pid\" 2>/dev/null || true\n"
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
                "SENDSPIN_STOP_MARKER": str(self.stop_marker),
                "SENDSPIN_WATCHDOG_GIVEUP_MARKER": str(self.giveup_marker),
                "SENDSPIN_LOGFILE": str(self.logfile),
                "SENDSPIN_START_STOP_DAEMON": str(self.fake_ssd),
                "SENDSPIN_RUNNER": str(self.daemon),
                "SENDSPIN_RUN_AS": "tc:staff",
                "SENDSPIN_CHOWN": "/bin/true",
                "SENDSPIN_CONFIG_TOOL": str(CONFIG_TOOL),
                "SENDSPIN_SKIP_PLAYER_VALIDATION": "1",
                "SENDSPIN_START_WAIT": "0",
                "SENDSPIN_ALSA_HINT_TOOL": str(self.alsa_hint),
                "SENDSPIN_DEVICE_ADAPTER": str(DEVICE_ADAPTER),
                "SENDSPIN_CONTROL_DIR": str(self.root / "control"),
                "SENDSPIN_MDNS_INIT": "/bin/true",
                "SENDSPIN_DBUS_INIT": "/bin/true",
                "SENDSPIN_ALSA_HINT_CALLS": str(self.hint_calls),
                "SENDSPIN_DEVICE_LIST_PIDFILE": str(self.root / "device-list.pid"),
                "SENDSPIN_DEVICE_LIST_LOCK": str(self.device_lock),
                "SENDSPIN_SECURITY_PIDFILE": str(self.root / "security.pid"),
                "SENDSPIN_SECURITY_LOCK": str(self.root / "security.lock"),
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
        state_dir = self.state / "cpp-state"
        self.assertIn(f"--state-dir {state_dir}", call)
        self.assertTrue(state_dir.is_dir())
        self.assertEqual(self.hint_calls.read_text(), "called\n")

    def test_start_selects_private_persistent_security_as_service_account(self):
        (self.state / "enabled").touch()
        chown_calls = self.root / "chown-calls"
        chown = self.root / "chown"
        chown.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{chown_calls}"\n')
        chown.chmod(0o755)
        self.env["SENDSPIN_CHOWN"] = str(chown)

        self.run_service("start")

        security = self.state / "cpp-state"
        self.assertIn(f"--state-dir {security}", self.calls.read_text())
        self.assertTrue(security.is_dir())
        self.assertEqual(security.stat().st_mode & 0o777, 0o700)
        self.assertIn(f"tc:staff {security}", chown_calls.read_text())

    def test_security_directory_symlink_is_rejected_without_changing_target(self):
        target = self.root / "unrelated-directory"
        target.mkdir(mode=0o755)
        (self.state / "cpp-state").symlink_to(target)

        result = self.run_service("pairing-token", check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(target.stat().st_mode & 0o777, 0o755)
        self.assertFalse(self.calls.exists())

    def security_command(self, failing=False):
        command = self.root / "security-command"
        command.write_text(
            "#!/bin/sh\n"
            'case "$*" in *"--offline-action "*) [ ! -f "$SENDSPIN_PIDFILE" ] || exit 42 ;; esac\n'
            'printf "TOKEN<private>&\\n"\n'
            + ("exit 7\n" if failing else "exit 0\n")
        )
        command.chmod(0o755)
        self.env["SENDSPIN_TEST_SECURITY_COMMAND"] = str(command)

    def test_pairing_token_preserves_running_service_without_logging_token(self):
        self.security_command()
        (self.state / "enabled").touch()
        self.run_service("start")
        original_pid = self.pidfile.read_text()

        result = self.run_service("pairing-token", check=False)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "TOKEN<private>&\n")
        self.assertEqual(self.pidfile.read_text(), original_pid)
        self.assertFalse(self.stop_marker.exists())
        calls = self.calls.read_text().splitlines()
        self.assertEqual(len(calls), 2)
        self.assertIn("-- pair-token --control-socket", calls[1])
        self.assertIn("-c tc:staff", calls[1])
        self.assertIn(f"--state-dir {self.state / 'cpp-state'}", calls[1])
        self.assertNotIn("TOKEN", self.logfile.read_text())
        self.assertFalse(Path(self.env["SENDSPIN_SECURITY_LOCK"]).exists())
        self.assertFalse(Path(self.env["SENDSPIN_SECURITY_PIDFILE"]).exists())

    def test_pairing_code_reads_live_status_without_restarting_or_persisting_code(self):
        (self.state / "enabled").touch()
        self.run_service("start")
        original_pid = self.pidfile.read_text()
        identity = self.state / "cpp-state/identity"
        identity.write_text("existing-identity")
        self.env["SENDSPIN_TEST_PLAYER_STATUS"] = (
            "name: Living Room\ntrust: unpaired\npairing: in progress with server-id\n"
            "pairing code: 012345\nstate: unknown\nplayer volume: 0\n"
        )

        result = self.run_service("pairing-code", check=False)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "012345\n")
        self.assertEqual(self.pidfile.read_text(), original_pid)
        os.kill(int(original_pid), 0)
        self.assertEqual(identity.read_text(), "existing-identity")
        self.assertEqual(list(identity.parent.iterdir()), [identity])
        self.assertFalse(self.stop_marker.exists())
        calls = self.calls.read_text().splitlines()
        self.assertEqual(len(calls), 2)
        self.assertIn("-- status --control-socket", calls[1])
        self.assertIn(str(self.root / "control/control.sock"), calls[1])
        self.assertIn("-c tc:staff", calls[1])
        self.assertNotIn("012345", self.logfile.read_text())
        self.assertFalse(Path(self.env["SENDSPIN_SECURITY_LOCK"]).exists())
        self.assertFalse(Path(self.env["SENDSPIN_SECURITY_PIDFILE"]).exists())
        ordinary_status = self.run_service("player-status")
        self.assertIn("trust: unpaired", ordinary_status.stdout)
        self.assertNotIn("012345", ordinary_status.stdout)

    def test_pairing_status_snapshot_preserves_running_player(self):
        import json
        stopped = self.run_service("pairing-status", check=False)
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        self.assertEqual(json.loads(stopped.stdout), {"state": "stopped", "code": "", "trust": "unknown"})
        self.assertFalse((self.state / "cpp-state").exists())
        self.assertFalse(self.calls.exists())
        (self.state / "enabled").touch()
        self.run_service("start")
        original_pid = self.pidfile.read_text()
        for text, expected in (
            ("trust: unpaired\npairing: in progress with server-id\npairing code: 012345\n", ("active", "012345", "unpaired")),
            ("trust: paired\npairing: none\n", ("paired", "", "paired")),
            ("trust: unpaired\npairing: none\n", ("idle", "", "unpaired")),
            ("trust: not connected\npairing: none\n", ("idle", "", "unknown")),
        ):
            self.env["SENDSPIN_TEST_PLAYER_STATUS"] = text
            reply = self.run_service("pairing-status", check=False)
            self.assertEqual(reply.returncode, 0, reply.stderr)
            self.assertEqual(json.loads(reply.stdout), dict(zip(("state", "code", "trust"), expected)))
            self.assertEqual(self.pidfile.read_text(), original_pid)
            self.assertFalse(Path(self.env["SENDSPIN_SECURITY_LOCK"]).exists())
        self.assertNotIn("012345", self.logfile.read_text())
        self.assertFalse(self.stop_marker.exists())

    def test_pairing_status_rejects_failed_or_invalid_output(self):
        (self.state / "enabled").touch()
        self.run_service("start")
        original_pid = self.pidfile.read_text()
        for text, status in (
            ("trust: unpaired\npairing: in progress with server-id\npairing code: 012345\n", "7"),
            ("pairing code: 012345\n", "0"),
            ("trust: paired\ntrust: unpaired\npairing: none\n", "0"),
            ("trust: unpaired\npairing: none\npairing code: 012345\n", "0"),
            ("trust: unpaired\npairing: in progress with id\npairing code: <bad>\n", "0"),
        ):
            self.env.update(SENDSPIN_TEST_PLAYER_STATUS=text, SENDSPIN_TEST_STATUS_EXIT=status)
            reply = self.run_service("pairing-status", check=False)
            self.assertIn("-- status --control-socket", self.calls.read_text())
            self.assertNotEqual(reply.returncode, 0)
            self.assertEqual(reply.stdout, "")
            self.assertEqual(self.pidfile.read_text(), original_pid)
            self.assertFalse(Path(self.env["SENDSPIN_SECURITY_LOCK"]).exists())

    def test_pairing_code_is_empty_when_no_pairing_is_active(self):
        (self.state / "enabled").touch()
        self.run_service("start")
        original_pid = self.pidfile.read_text()
        self.env["SENDSPIN_TEST_PLAYER_STATUS"] = "pairing: none\ntrust: paired\n"

        result = self.run_service("pairing-code", check=False)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(self.pidfile.read_text(), original_pid)
        self.assertFalse(Path(self.env["SENDSPIN_SECURITY_LOCK"]).exists())

    def test_pairing_code_rejects_failed_or_malformed_status_without_partial_output(self):
        (self.state / "enabled").touch()
        self.run_service("start")
        original_pid = self.pidfile.read_text()
        for output, status in (("pairing code: 012345\n", "7"),
                               ("pairing code: <invalid>\n", "0")):
            with self.subTest(output=output, status=status):
                self.env["SENDSPIN_TEST_PLAYER_STATUS"] = output
                self.env["SENDSPIN_TEST_STATUS_EXIT"] = status

                result = self.run_service("pairing-code", check=False)

                self.assertIn("-- status --control-socket", self.calls.read_text())
                self.assertEqual(result.returncode, 7 if status == "7" else 1)
                self.assertEqual(result.stdout, "")
                self.assertEqual(self.pidfile.read_text(), original_pid)
                self.assertFalse(Path(self.env["SENDSPIN_SECURITY_LOCK"]).exists())
                self.assertFalse(Path(self.env["SENDSPIN_SECURITY_PIDFILE"]).exists())

    def test_pairing_code_reports_stopped_without_starting_or_creating_identity(self):
        self.stop_marker.touch()

        result = self.run_service("pairing-code", check=False)

        self.assertEqual(result.returncode, 3)
        self.assertEqual(result.stdout, "")
        self.assertIn("stopped", result.stderr.lower())
        self.assertFalse(self.calls.exists())
        self.assertFalse((self.state / "cpp-state").exists())
        self.assertFalse((self.state / "enabled").exists())
        self.assertTrue(self.stop_marker.exists())
        self.assertFalse(Path(self.env["SENDSPIN_SECURITY_LOCK"]).exists())

    def test_pairing_mutations_do_not_enable_or_start_stopped_service(self):
        self.security_command()
        self.stop_marker.touch()
        for action in ("pairing-token", "reset-pairings", "require-pairing", "allow-unpaired"):
            with self.subTest(action=action):
                result = self.run_service(action, check=False)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertFalse((self.state / "enabled").exists())
                self.assertFalse(self.pidfile.exists())
                self.assertTrue(self.stop_marker.exists())
                if action in ("require-pairing", "allow-unpaired"):
                    self.assertIn("allow-unpaired = " + str(action == "allow-unpaired").lower(), self.config.read_text())

    def test_failed_security_mutation_restores_previously_running_service(self):
        self.security_command(failing=True)
        (self.state / "enabled").touch()
        self.run_service("start")
        original_pid = self.pidfile.read_text()

        result = self.run_service("reset-pairings", check=False)

        self.assertEqual(result.returncode, 7)
        self.assertEqual(result.stdout, "", "failed action released a partial token")
        self.assertNotEqual(self.pidfile.read_text(), original_pid)
        self.assertFalse(self.stop_marker.exists())
        self.assertNotIn("TOKEN", self.logfile.read_text())
        self.assertFalse(Path(self.env["SENDSPIN_SECURITY_LOCK"]).exists())

    def test_security_status_does_not_initialize_absent_identity(self):
        result = self.run_service("security-status", check=False)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("client_id=uninitialized", result.stdout)
        self.assertFalse((self.state / "cpp-state").exists())
        self.assertFalse(self.calls.exists())
        self.assertFalse(self.stop_marker.exists())

    def test_initialized_security_status_is_read_only_and_runs_as_service_account(self):
        security = self.state / "cpp-state"
        security.mkdir()
        identity = security / "identity.json"
        identity.write_text("existing-identity")
        command = self.root / "security-command"
        command.write_text(
            "#!/bin/sh\n"
            "printf 'client_id=device-id\\npaired=true\\nrequire_pairing=true\\n'\n"
        )
        command.chmod(0o755)
        self.env["SENDSPIN_TEST_SECURITY_COMMAND"] = str(command)

        result = self.run_service("security-status")

        self.assertEqual(result.stdout, "client_id=device-id\npaired=yes\nallow_unpaired=no\n")
        self.assertEqual(identity.read_text(), "existing-identity")
        self.assertEqual(list(security.iterdir()), [identity])
        self.assertFalse(self.stop_marker.exists())
        call = self.calls.read_text()
        self.assertIn("-c tc:staff", call)
        self.assertIn("--offline-action status", call)
        self.assertNotIn("--stop", call)
        self.assertFalse(Path(self.env["SENDSPIN_SECURITY_PIDFILE"]).exists())

    def test_security_lock_rejects_concurrent_mutation_and_lifecycle_start(self):
        lock = Path(self.env["SENDSPIN_SECURITY_LOCK"])
        lock.mkdir()
        (self.state / "enabled").touch()
        self.stop_marker.touch()

        for action in ("pairing-token", "start", "boot", "stop", "restart"):
            with self.subTest(action=action):
                result = self.run_service(action, check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("in progress", result.stderr)
                self.assertTrue(self.stop_marker.exists())
                self.assertFalse(self.calls.exists())

    def pause_alsa_preparation(self):
        entered = self.root / "alsa-entered"
        release = self.root / "alsa-release"
        self.alsa_hint.write_text(
            "#!/bin/sh\n"
            f'touch "{entered}"\n'
            f'while [ ! -f "{release}" ]; do sleep 0.01; done\n'
        )
        return entered, release

    def wait_for_marker(self, marker, process):
        deadline = time.monotonic() + 2
        while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(marker.exists(), "service did not reach the preparation barrier")

    def test_inflight_startup_excludes_mutation_until_launch_and_completion(self):
        (self.state / "enabled").touch()
        self.security_command()
        entered, release = self.pause_alsa_preparation()
        lock = Path(self.env["SENDSPIN_SECURITY_LOCK"])
        for action in ("start", "boot", "restart"):
            with self.subTest(action=action):
                entered.unlink(missing_ok=True)
                release.unlink(missing_ok=True)
                self.calls.unlink(missing_ok=True)
                startup = subprocess.Popen([str(SERVICE), action], env=self.env,
                                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                try:
                    self.wait_for_marker(entered, startup)
                    mutation = self.run_service("reset-pairings", check=False)
                    held_during_preparation = lock.exists()
                    mutation_called = self.calls.exists() and "--offline-action" in self.calls.read_text()
                    release.touch()
                    stdout, stderr = startup.communicate(timeout=3)
                finally:
                    release.touch()
                    if startup.poll() is None:
                        startup.kill()
                    startup.communicate(timeout=3)

                released_after_startup = not lock.exists()
                running = self.run_service("status", check=False)
                self.run_service("stop")
                self.assertEqual(startup.returncode, 0, stdout + stderr)
                self.assertNotEqual(mutation.returncode, 0, "mutation entered during in-flight startup")
                self.assertTrue(held_during_preparation)
                self.assertFalse(mutation_called)
                self.assertTrue(released_after_startup)
                self.assertEqual(running.returncode, 0)

    def test_restart_retains_shared_lock_across_stop_and_reentrant_start(self):
        (self.state / "enabled").touch()
        self.fake_ssd.write_text(self.fake_ssd.read_text().replace(
            '#!/bin/sh\n', '#!/bin/sh\n[ -d "$SENDSPIN_SECURITY_LOCK" ] || exit 47\n', 1,
        ))

        started = self.run_service("start", check=False)
        self.assertEqual(started.returncode, 0, started.stderr)
        original_pid = self.pidfile.read_text()
        restarted = self.run_service("restart", check=False)

        self.assertEqual(restarted.returncode, 0, restarted.stderr)
        self.assertNotEqual(self.pidfile.read_text(), original_pid)
        self.assertFalse(Path(self.env["SENDSPIN_SECURITY_LOCK"]).exists())
        calls = self.calls.read_text().splitlines()
        self.assertEqual(len(calls), 3)
        self.assertIn("--start", calls[0])
        self.assertIn("--stop", calls[1])
        self.assertIn("--start", calls[2])

    def test_lifecycle_lock_is_cleaned_after_failure_and_signal(self):
        (self.state / "enabled").touch()
        lock = Path(self.env["SENDSPIN_SECURITY_LOCK"])
        self.config.unlink()
        failed = self.run_service("start", check=False)
        self.assertNotEqual(failed.returncode, 0)
        self.assertFalse(lock.exists())
        self.config.write_text('name = Test\n')
        entered, release = self.pause_alsa_preparation()
        startup = subprocess.Popen([str(SERVICE), "start"], env=self.env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            self.wait_for_marker(entered, startup)
            self.assertTrue(lock.exists())
            startup.send_signal(signal.SIGTERM)
            release.touch()
            startup.wait(timeout=3)
            self.assertNotEqual(startup.returncode, 0)
            self.assertFalse(lock.exists())
            self.assertFalse(self.calls.exists())
        finally:
            release.touch()
            if startup.poll() is None:
                startup.kill()
            startup.wait(timeout=3)
        self.run_service("start")
        self.env["SENDSPIN_TEST_FAIL_STOP"] = "1"
        failed_stop = self.run_service("stop", check=False)
        self.assertNotEqual(failed_stop.returncode, 0)
        self.assertFalse(lock.exists())
        self.assertTrue(self.stop_marker.exists())

    def test_security_restoration_keeps_lock_and_cleans_it_on_signal(self):
        (self.state / "enabled").touch()
        self.run_service("start")
        self.security_command()
        entered, release = self.pause_alsa_preparation()
        lock = Path(self.env["SENDSPIN_SECURITY_LOCK"])
        mutation = subprocess.Popen([str(SERVICE), "reset-pairings"], env=self.env,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            self.wait_for_marker(entered, mutation)
            self.assertTrue(lock.exists())
            concurrent = self.run_service("reset-pairings", check=False)
            self.assertNotEqual(concurrent.returncode, 0)
            mutation.send_signal(signal.SIGTERM)
            time.sleep(0.1)
            self.assertIsNone(mutation.poll(), "owner exited before the restore child finished")
            self.assertTrue(lock.exists())
            release.touch()
            mutation.communicate(timeout=3)
            self.assertNotEqual(mutation.returncode, 0)
            self.assertFalse(lock.exists(), "signal during restoration left the operation lock behind")
            self.assertFalse(Path(self.env["SENDSPIN_SECURITY_PIDFILE"]).exists())
        finally:
            release.touch()
            if mutation.poll() is None:
                mutation.kill()
            mutation.communicate(timeout=3)

    def test_security_timeout_kills_child_cleans_lock_and_restores_running_service(self):
        self.security_command()
        (self.state / "enabled").touch()
        self.run_service("start")
        original_pid = self.pidfile.read_text()
        child_pidfile = self.root / "security-child.pid"
        command = Path(self.env["SENDSPIN_TEST_SECURITY_COMMAND"])
        command.write_text(
            "#!/bin/sh\n"
            "trap '' TERM\n"
            f'echo $$ > "{child_pidfile}"\n'
            "exec /bin/sleep 30\n"
        )
        timeout = self.root / "timeout"
        timeout.symlink_to(os.environ.get("PCP_TEST_BUSYBOX", "/usr/bin/busybox"))
        self.env.update({"SENDSPIN_TIMEOUT_COMMAND": str(timeout),
                         "SENDSPIN_SECURITY_TIMEOUT": "1", "SENDSPIN_SECURITY_KILL_AFTER": "1"})

        started = time.monotonic()
        try:
            result = subprocess.run([str(SERVICE), "reset-pairings"], env=self.env,
                                    text=True, capture_output=True, timeout=4)
            try:
                os.kill(int(child_pidfile.read_text()), 0)
                child_running = True
            except ProcessLookupError:
                child_running = False
        finally:
            if child_pidfile.exists():
                try:
                    os.kill(int(child_pidfile.read_text()), signal.SIGKILL)
                except ProcessLookupError:
                    pass

        self.assertNotEqual(result.returncode, 0)
        self.assertLess(time.monotonic() - started, 3.5)
        self.assertFalse(child_running, "timed-out security command was not reaped")
        self.assertNotEqual(self.pidfile.read_text(), original_pid)
        self.assertFalse(self.stop_marker.exists())
        self.assertFalse(Path(self.env["SENDSPIN_SECURITY_PIDFILE"]).exists())
        self.assertFalse(Path(self.env["SENDSPIN_SECURITY_LOCK"]).exists())

    def test_start_fails_when_player_or_config_is_missing(self):
        (self.state / "enabled").touch()
        self.config.unlink()
        missing_config = self.run_service("start", check=False)
        self.config.write_text('name = Test\n')
        self.daemon.unlink()
        missing_daemon = self.run_service("start", check=False)

        self.assertNotEqual(missing_config.returncode, 0)
        self.assertIn("configuration", missing_config.stderr.lower())
        self.assertNotEqual(missing_daemon.returncode, 0)
        self.assertIn("binary", missing_daemon.stderr.lower())

    def test_devices_lists_machine_catalog_as_service_user_without_running_setup(self):
        self.env["SENDSPIN_TEST_DEVICE_OUTPUT"] = DEVICE_FIXTURE

        result = self.run_service("devices")

        self.assertEqual(result.stdout, DEVICE_CATALOG)
        call = self.calls.read_text()
        self.assertIn("--start", call)
        self.assertIn("-c tc:staff", call)
        self.assertIn(f"--exec {self.daemon}", call)
        self.assertIn("-- -l", call)
        self.assertFalse(self.hint_calls.exists())

    def test_devices_is_read_only_even_when_real_hint_helper_would_modify_asound(self):
        asound = self.root / "asound.conf"
        original = "pcm.equal {\n    type plug\n    slave.pcm plugequal\n}\n"
        asound.write_text(original)
        self.env["SENDSPIN_ALSA_HINT_TOOL"] = str(ALSA_HINT_TOOL)
        self.env["SENDSPIN_ASOUND_CONF"] = str(asound)
        self.env["SENDSPIN_TEST_DEVICE_OUTPUT"] = DEVICE_FIXTURE

        result = self.run_service("devices")

        self.assertEqual(result.stdout, DEVICE_CATALOG)
        self.assertEqual(result.stderr, "")
        self.assertEqual(asound.read_text(), original)

    def test_devices_rejects_empty_service_account_without_invoking_player(self):
        self.env["SENDSPIN_RUN_AS"] = ""

        result = self.run_service("devices", check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("service account", result.stderr.lower())
        self.assertFalse(self.calls.exists())

    def test_prepare_is_explicit_state_changing_action_that_installs_hint(self):
        asound = self.root / "asound.conf"
        asound.write_text("pcm.equal {\n    type plug\n    slave.pcm plugequal\n}\n")
        self.pcp_config.write_text(
            'SQUEEZELITE="no"\n'
            'ALSAeq="yes"\n'
            'EQUAL_OUT_DEVICE="hw:CARD=IQaudIODAC,DEV=0"\n'
        )
        pcm_module = self.root / "libasound_module_pcm_equal.so"
        ctl_module = self.root / "libasound_module_ctl_equal.so"
        caps_module = self.root / "caps.so"
        for runtime_file in (pcm_module, ctl_module, caps_module):
            runtime_file.touch()
        self.env.update(
            {
                "SENDSPIN_ALSA_HINT_TOOL": str(ALSA_HINT_TOOL),
                "SENDSPIN_ASOUND_CONF": str(asound),
                "SENDSPIN_ALSA_PCM_EQUAL_MODULE": str(pcm_module),
                "SENDSPIN_ALSA_CTL_EQUAL_MODULE": str(ctl_module),
                "SENDSPIN_ALSA_CAPS_MODULE": str(caps_module),
            }
        )

        result = self.run_service("prepare")

        self.assertEqual(result.stdout, "")
        self.assertIn('description "ALSA Equalizer"', asound.read_text())

    def test_start_propagates_incomplete_equalizer_error_without_launching_player(self):
        (self.state / "enabled").touch()
        asound = self.root / "asound.conf"
        asound.write_text(
            "pcm.equal {\n"
            "    hint {\n"
            "        show on\n"
            '        description "ALSA Equalizer"\n'
            "    }\n"
            "    type plug\n"
            "    slave.pcm plugequal\n"
            "}\n"
        )
        self.pcp_config.write_text(
            'SQUEEZELITE="no"\n'
            'ALSAeq="yes"\n'
            'EQUAL_OUT_DEVICE="hw:CARD=IQaudIODAC,DEV=0"\n'
        )
        missing_pcm_module = self.root / "missing-pcm-equal.so"
        ctl_module = self.root / "libasound_module_ctl_equal.so"
        caps_module = self.root / "caps.so"
        ctl_module.touch()
        caps_module.touch()
        self.env.update(
            {
                "SENDSPIN_ALSA_HINT_TOOL": str(ALSA_HINT_TOOL),
                "SENDSPIN_ASOUND_CONF": str(asound),
                "SENDSPIN_ALSA_PCM_EQUAL_MODULE": str(missing_pcm_module),
                "SENDSPIN_ALSA_CTL_EQUAL_MODULE": str(ctl_module),
                "SENDSPIN_ALSA_CAPS_MODULE": str(caps_module),
            }
        )

        result = self.run_service("start", check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("PCM equalizer module is missing", result.stderr)
        self.assertIn("could not expose", result.stderr)
        self.assertNotIn('description "ALSA Equalizer"', asound.read_text())
        self.assertFalse(self.calls.exists())

    def test_devices_propagates_enumeration_failure_and_removes_temporary_pidfile(self):
        device_pidfile = Path(self.env["SENDSPIN_DEVICE_LIST_PIDFILE"])
        self.env["SENDSPIN_TEST_DEVICE_STATUS"] = "7"

        result = self.run_service("devices", check=False)

        self.assertEqual(result.returncode, 7)
        self.assertFalse(device_pidfile.exists())
        self.assertFalse(self.hint_calls.exists())

    def test_devices_timeout_is_bounded_and_cleans_pid_and_lock(self):
        busybox_timeout = self.root / "timeout"
        busybox_timeout.symlink_to(
            os.environ.get("PCP_TEST_BUSYBOX", "/usr/bin/busybox")
        )
        enumerator_pid = self.root / "term-resistant-enumerator.pid"
        enumerator = self.root / "term-resistant-enumerator"
        enumerator.write_text(
            "#!/usr/bin/python3\n"
            "import os, pathlib, signal, time\n"
            f"pathlib.Path({str(enumerator_pid)!r}).write_text(str(os.getpid()))\n"
            "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
            "time.sleep(30)\n"
        )
        enumerator.chmod(0o755)
        self.env["SENDSPIN_TIMEOUT_COMMAND"] = str(busybox_timeout)
        self.env["SENDSPIN_TEST_DEVICE_COMMAND"] = str(enumerator)
        self.env["SENDSPIN_DEVICE_LIST_TIMEOUT"] = "1"
        self.env["SENDSPIN_DEVICE_LIST_KILL_AFTER"] = "1"

        started = time.monotonic()
        try:
            result = subprocess.run(
                [str(SERVICE), "devices"],
                env=self.env,
                text=True,
                capture_output=True,
                check=False,
                timeout=4,
            )
        finally:
            elapsed = time.monotonic() - started
            if enumerator_pid.exists():
                pid = int(enumerator_pid.read_text())
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass

        self.assertNotEqual(result.returncode, 0)
        self.assertLess(elapsed, 3.5)
        pid = int(enumerator_pid.read_text())
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        self.assertFalse(Path(self.env["SENDSPIN_DEVICE_LIST_PIDFILE"]).exists())
        self.assertFalse(self.device_lock.exists())

    def test_devices_signals_kill_child_before_releasing_lock(self):
        busybox_timeout = self.root / "timeout"
        busybox_timeout.symlink_to(
            os.environ.get("PCP_TEST_BUSYBOX", "/usr/bin/busybox")
        )
        enumerator_pid = self.root / "signalled-enumerator.pid"
        enumerator = self.root / "signalled-enumerator"
        enumerator.write_text(
            "#!/usr/bin/python3\n"
            "import os, pathlib, signal, time\n"
            f"pathlib.Path({str(enumerator_pid)!r}).write_text(str(os.getpid()))\n"
            "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
            "time.sleep(30)\n"
        )
        enumerator.chmod(0o755)
        self.env["SENDSPIN_TIMEOUT_COMMAND"] = str(busybox_timeout)
        self.env["SENDSPIN_TEST_DEVICE_COMMAND"] = str(enumerator)
        self.env["SENDSPIN_DEVICE_LIST_TIMEOUT"] = "30"
        self.env["SENDSPIN_DEVICE_LIST_KILL_AFTER"] = "1"

        for wrapper_signal in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
            with self.subTest(signal=wrapper_signal.name):
                enumerator_pid.unlink(missing_ok=True)
                service = subprocess.Popen(
                    [str(SERVICE), "devices"],
                    env=self.env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                try:
                    deadline = time.monotonic() + 2
                    while not enumerator_pid.exists() and time.monotonic() < deadline:
                        time.sleep(0.01)
                    self.assertTrue(enumerator_pid.exists())
                    pid = int(enumerator_pid.read_text())

                    started = time.monotonic()
                    service.send_signal(wrapper_signal)
                    service.wait(timeout=3)
                    elapsed = time.monotonic() - started

                    self.assertLess(elapsed, 2.5)
                    with self.assertRaises(ProcessLookupError):
                        os.kill(pid, 0)
                    self.assertFalse(
                        Path(self.env["SENDSPIN_DEVICE_LIST_PIDFILE"]).exists()
                    )
                    self.assertFalse(self.device_lock.exists())
                finally:
                    if service.poll() is None:
                        service.kill()
                        service.wait()
                    if enumerator_pid.exists():
                        try:
                            os.kill(int(enumerator_pid.read_text()), signal.SIGKILL)
                        except ProcessLookupError:
                            pass

    def test_devices_rejects_concurrent_enumeration(self):
        self.device_lock.mkdir()

        result = self.run_service("devices", check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("already in progress", result.stderr)
        self.assertFalse(self.calls.exists())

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

    def test_stop_writes_stop_intent_marker_even_when_not_running(self):
        self.run_service("stop")

        self.assertTrue(self.stop_marker.exists())

        self.run_service("stop")

        self.assertTrue(self.stop_marker.exists())

    def test_stop_failure_preserves_stop_intent_marker(self):
        (self.state / "enabled").touch()
        self.run_service("start")
        self.env["SENDSPIN_TEST_FAIL_STOP"] = "1"

        self.run_service("stop", check=False)

        self.assertTrue(self.stop_marker.exists())

    def test_start_clears_stop_intent_marker(self):
        (self.state / "enabled").touch()
        self.stop_marker.write_text("")

        self.run_service("start")

        self.assertFalse(self.stop_marker.exists())

    def test_start_clears_watchdog_give_up_marker(self):
        (self.state / "enabled").touch()
        self.giveup_marker.write_text("")

        self.run_service("start")

        self.assertFalse(self.giveup_marker.exists())

    def test_status_reports_watchdog_give_up(self):
        self.giveup_marker.write_text("")

        result = self.run_service("status", check=False)

        self.assertIn("not running", result.stdout.lower())
        self.assertIn("gave up", result.stdout.lower())

    def test_start_clears_give_up_marker_before_status_check(self):
        (self.state / "enabled").touch()
        self.giveup_marker.write_text("")

        self.run_service("start")

        result = self.run_service("status")

        self.assertIn("running", result.stdout.lower())
        self.assertNotIn("gave up", result.stdout.lower())

    def test_precheck_succeeds_when_ready(self):
        (self.state / "enabled").touch()

        result = self.run_service("precheck")

        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertFalse(self.calls.exists())

    def test_precheck_reports_disabled_state(self):
        result = self.run_service("precheck", check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("disabled", result.stdout.lower())

    def test_precheck_reports_squeezelite_conflict(self):
        (self.state / "enabled").touch()
        self.pcp_config.write_text('SQUEEZELITE="yes"\n')

        result = self.run_service("precheck", check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("squeezelite", result.stdout.lower())
        self.assertFalse(self.calls.exists())

    def test_precheck_reports_all_blockers_at_once(self):
        self.config.unlink()

        result = self.run_service("precheck", check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("disabled", result.stdout.lower())
        self.assertIn("configuration is missing", result.stdout.lower())

    def test_precheck_reports_squeezelite_while_disabled(self):
        self.config.write_text('name: "Test"\n')
        self.pcp_config.write_text('SQUEEZELITE="yes"\n')

        result = self.run_service("precheck", check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("disabled", result.stdout.lower())
        self.assertIn("squeezelite", result.stdout.lower())

    def test_precheck_reports_missing_configuration(self):
        (self.state / "enabled").touch()
        self.config.unlink()

        result = self.run_service("precheck", check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("configuration", result.stdout.lower())
        self.assertFalse(self.calls.exists())


if __name__ == "__main__":
    unittest.main()
