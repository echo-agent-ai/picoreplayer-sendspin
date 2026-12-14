"""Focused real-player regressions; run explicitly in a loopback-only container."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import unittest


@unittest.skipUnless(os.environ.get("CPP_PLAYER"), "explicit isolated C++ runtime required")
class CppPlayerRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.assertEqual(set(os.listdir("/sys/class/net")), {"lo"})
        self.player = os.environ["CPP_PLAYER"]
        self.temporary = tempfile.TemporaryDirectory(prefix="pcp-", dir="/work")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.state = self.root / "state-dir"
        self.config = self.root / "player.conf"
        self.config.write_text("output = null\nno-mdns = true\n")
        self.control = self.root / "control.sock"
        self.flags = ["--config", str(self.config), "--state-dir", str(self.state),
                      "--control-socket", str(self.control), "--logfile", str(self.root / "player.log")]

    def run_player(self, *arguments, succeeds=True):
        result = subprocess.run([self.player, *arguments, *self.flags],
                                capture_output=True, text=True, timeout=10)
        if succeeds:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0)
        return result

    def start_status_stop(self, before_stop=None):
        console = (self.root / "console.log").open("w")
        self.addCleanup(console.close)
        process = subprocess.Popen([self.player, *self.flags],
                                   stdout=console, stderr=console)
        try:
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                self.assertIsNone(process.poll(), "player exited before readiness")
                if self.control.exists():
                    result = subprocess.run(
                        [self.player, "status", "--config", str(self.config),
                         "--control-socket", str(self.control)],
                        capture_output=True, text=True, timeout=3,
                    )
                    if result.returncode == 0:
                        if before_stop:
                            before_stop()
                        return result.stdout
                time.sleep(0.05)
            self.fail("control readiness timed out")
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
                self.fail("player did not stop on TERM")
            self.assertFalse(self.control.exists())

    def test_check_config_has_no_state_or_socket_side_effects(self):
        self.state.mkdir(mode=0o700)
        sentinel = self.state / "state"
        sentinel.write_bytes(b"unchanged identity and volume sentinel\n")
        self.config.write_text("name = pCP test\noutput = default\nserver = mdns:\n"
                               "buffer-ms = 100\noutput-delay = 85\nmax-sample-rate = 48000\n"
                               "max-bit-depth = 16\npreferred-codec = pcm\nallow-unpaired = false\n")
        self.run_player("--check-config")
        self.config.write_text("buffer-ms = 5000\n")
        self.run_player("--check-config", succeeds=False)
        self.assertEqual(sentinel.read_bytes(), b"unchanged identity and volume sentinel\n")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["player.conf", "state-dir"])

    def test_offline_status_token_and_reset_preserve_identity(self):
        status = self.run_player("--offline-action", "status").stdout
        self.assertIn("client_id=uninitialized", status)
        self.assertFalse(self.state.exists())
        token = self.run_player("--offline-action", "token").stdout.strip()
        self.assertIsNotNone(re.fullmatch(r"SP:0[A-Z3-79]{103}", token), "invalid upstream token shape")
        before = (self.state / "state").read_bytes()
        status = self.run_player("--offline-action", "status").stdout
        identity = re.search(r"^client_id=(\S+)$", status, re.M).group(1)
        self.assertEqual(len(identity), 43)
        self.assertNotIn("SP:", status)
        self.assertEqual((self.state / "state").read_bytes(), before)
        self.run_player("--offline-action", "reset")
        after = self.run_player("--offline-action", "status").stdout
        self.assertIn("client_id=" + identity, after)
        self.assertIn("paired=false", after)
        self.assertFalse(self.control.exists())
        self.assertEqual((self.state / "state").stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o700)

    def test_safe_startup_restores_only_a_valid_volume_and_mute_pair(self):
        status = self.start_status_stop()
        self.assertIn("player volume: 0 ", status)
        state_file = self.state / "state"
        for content in ("broken state\n", "volume = 101\nmuted = false\n",
                        "volume = 80\nmuted = broken\n"):
            with self.subTest(content=content):
                state_file.write_text(content)
                self.assertIn("player volume: 0 ", self.start_status_stop())
        state_file.write_text("volume = 23\nmuted = true\n")
        restored = self.start_status_stop()
        self.assertIn("player volume: 23", restored)
        self.assertIn("muted", restored)

    def test_local_gain_requires_persistence_before_application(self):
        def control(*args):
            return subprocess.run(
                [self.player, *args, "--config", str(self.config), "--control-socket", str(self.control)],
                capture_output=True, text=True, timeout=3,
            )

        def gain():
            status = control("status")
            self.assertEqual(status.returncode, 0, status.stderr)
            return next(line for line in status.stdout.splitlines() if "player volume:" in line)

        def exercise():
            self.assertEqual(control("player-vol", "23").returncode, 0)
            before = gain()
            self.assertIn("player volume: 23", before)
            saved = self.state / "state"
            original = saved.read_bytes()
            # Block atomic replacement even when the fixture runs as root.
            backup = self.root / "backup"
            saved.rename(backup)
            saved.mkdir()
            try:
                for args in (("player-mute", "on"), ("player-vol", "80")):
                    with self.subTest(command=args[0]):
                        result = control(*args)
                        self.assertNotEqual(result.returncode, 0, result.stdout)
                        self.assertIn("could not be saved", result.stderr)
                        self.assertEqual(gain(), before)
            finally:
                saved.rmdir()
                backup.rename(saved)
            self.assertEqual(saved.read_bytes(), original)
            self.assertEqual(control("player-mute", "on").returncode, 0)
            self.assertIn("muted", gain())

        self.start_status_stop(exercise)
        restored = self.start_status_stop()
        self.assertIn("player volume: 23", restored)
        self.assertIn("muted", restored)

    def test_saved_configuration_delay_overrides_remembered_runtime_delay(self):
        def set_delay():
            result = subprocess.run(
                [self.player, "delay", "200", "--config", str(self.config),
                 "--control-socket", str(self.control)],
                capture_output=True, text=True, timeout=3,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
        self.start_status_stop(set_delay)
        self.config.write_text("output = null\nno-mdns = true\noutput-delay = 85\n")
        self.assertIn("output delay: 85 ms", self.start_status_stop())

    def test_pairing_token_never_appears_in_routine_startup_logs(self):
        self.flags = self.flags[:-2]
        self.start_status_stop()
        self.assertFalse("SP:" in (self.root / "console.log").read_text(), "startup logged a token")
