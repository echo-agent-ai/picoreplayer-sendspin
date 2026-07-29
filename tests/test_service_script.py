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
            "case \"$*\" in *--list-audio-devices*)\n"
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
                "SENDSPIN_LOGFILE": str(self.logfile),
                "SENDSPIN_START_STOP_DAEMON": str(self.fake_ssd),
                "SENDSPIN_RUNNER": str(self.daemon),
                "SENDSPIN_RUN_AS": "tc:staff",
                "SENDSPIN_CHOWN": "/bin/true",
                "SENDSPIN_START_WAIT": "0",
                "SENDSPIN_ALSA_HINT_TOOL": str(self.alsa_hint),
                "SENDSPIN_ALSA_HINT_CALLS": str(self.hint_calls),
                "SENDSPIN_DEVICE_LIST_PIDFILE": str(self.root / "device-list.pid"),
                "SENDSPIN_DEVICE_LIST_LOCK": str(self.device_lock),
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
        state_file = self.state / "player-state" / "state.json"
        self.assertIn(f"--state-file {state_file}", call)
        self.assertTrue(state_file.parent.is_dir())
        self.assertEqual(self.hint_calls.read_text(), "called\n")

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

    def test_devices_lists_machine_catalog_as_service_user_without_running_setup(self):
        catalog = (
            "sendspin-audio-devices-v1\n"
            "0\tequal\tALSA+Equalizer\n"
        )
        self.env["SENDSPIN_TEST_DEVICE_OUTPUT"] = catalog

        result = self.run_service("devices")

        self.assertEqual(result.stdout, catalog)
        call = self.calls.read_text()
        self.assertIn("--start", call)
        self.assertIn("-c tc:staff", call)
        self.assertIn(f"--exec {self.daemon}", call)
        self.assertIn("--list-audio-devices", call)
        self.assertIn("--list-audio-devices-format url-tsv", call)
        self.assertFalse(self.hint_calls.exists())

    def test_devices_is_read_only_even_when_real_hint_helper_would_modify_asound(self):
        asound = self.root / "asound.conf"
        original = "pcm.equal {\n    type plug\n    slave.pcm plugequal\n}\n"
        asound.write_text(original)
        self.env["SENDSPIN_ALSA_HINT_TOOL"] = str(ALSA_HINT_TOOL)
        self.env["SENDSPIN_ASOUND_CONF"] = str(asound)
        catalog = "sendspin-audio-devices-v1\n0\tequal\tALSA+Equalizer\n"
        self.env["SENDSPIN_TEST_DEVICE_OUTPUT"] = catalog

        result = self.run_service("devices")

        self.assertEqual(result.stdout, catalog)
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


if __name__ == "__main__":
    unittest.main()
