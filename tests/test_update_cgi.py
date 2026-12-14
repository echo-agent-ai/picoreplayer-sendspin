import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.parse import urlencode

from update_fixture import ROOT, UPDATER, player_data, seed_store


CGI = ROOT / "overlay/bootstrap/var/www/cgi-bin/sendspin-update.cgi"


class UpdateCgiTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        fixture = self.fixture = seed_store(self.root)
        from store import Store
        self.store = Store(str(fixture["state"]), str(fixture["run"]), str(fixture["trust"]))
        self.store.boot_select()
        self.selection = fixture["state"] / "updates/selection.json"
        self.reboot_marker = self.root / "rebooted"
        reboot = self.root / "exitcheck"
        reboot.write_text('#!/bin/sh\n[ "$#" -eq 1 ] && [ "$1" = reboot ] || exit 1\nprintf "reboot\\n" >> "' + str(self.reboot_marker) + '"\n')
        reboot.chmod(0o755)
        sudo_guard = self.root / "sudo"
        sudo_guard.write_text("#!/bin/sh\necho 'Isolated CGI environment not wired' >&2\nexit 126\n")
        sudo_guard.chmod(0o755)
        self.env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(ROOT / "pcp_sendspin"),
                    "PATH": str(self.root) + ":" + os.environ["PATH"],
                    "SENDSPIN_UPDATE_PYTHON": sys.executable, "SENDSPIN_UPDATE_CODE_ROOT": str(UPDATER),
                    "SENDSPIN_UPDATE_COMMAND": str(ROOT / "overlay/bootstrap/usr/local/bin/pcp-sendspin-update"),
                    "SENDSPIN_UPDATE_STATE_ROOT": str(fixture["state"]), "SENDSPIN_UPDATE_RUN_ROOT": str(fixture["run"]),
                    "SENDSPIN_UPDATE_TRUST_ROOT": str(fixture["trust"]), "SENDSPIN_UPDATE_REBOOT_COMMAND": str(reboot),
                    "HTTP_HOST": "pcp.test", "HTTP_ORIGIN": "http://pcp.test", "HTTP_SEC_FETCH_SITE": "same-origin"}
        self.before = player_data(fixture["state"])
        self.token = self.get_token()

    def request(self, method="GET", body=b"", content_type="application/x-www-form-urlencoded", extra=None):
        response = subprocess.run([str(CGI)], cwd=self.root, input=body, capture_output=True,
                                  env={**self.env, "REQUEST_METHOD": method, "CONTENT_TYPE": content_type,
                                       "CONTENT_LENGTH": str(len(body)), **(extra or {})}, timeout=10)
        self.assertEqual(response.returncode, 0, response.stderr.decode())
        head, content = response.stdout.split(b"\r\n\r\n", 1)
        self.assertIn(b"Cache-Control: no-store", head)
        self.assertNotIn(b"Access-Control-Allow-Origin", head)
        return head, content

    def get_token(self):
        _, body = self.request()
        match = re.search(rb'name="csrf_token" value="([0-9a-f]{48})"', body)
        self.assertIsNotNone(match, "Standalone protected update page is not implemented")
        return match.group(1).decode()

    def form(self, action, token=None, **fields):
        body = urlencode(dict(action=action, csrf_token=self.token if token is None else token, **fields)).encode()
        _, content = self.request("POST", body)
        return json.loads(content)

    def upload(self):
        _, body = self.request("POST", (self.token + "\n").encode() + self.fixture["b"]["bundle"].read_bytes(),
                               "application/octet-stream")
        return json.loads(body)

    def reboot_boundary(self):
        shutil.rmtree(self.fixture["run"])
        self.store.boot_select()
        self.token = self.get_token()

    def test_verified_upload_previews_without_selecting(self):
        before = self.selection.read_bytes()
        result = self.upload()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["candidate"]["release"], "test-B")
        self.assertEqual(result["candidate"]["id"], self.fixture["b"]["generation"])
        self.assertEqual(self.selection.read_bytes(), before)
        self.assertFalse(self.reboot_marker.exists())
        self.assertEqual(player_data(self.fixture["state"]), self.before)

    def test_protected_install_rollback_and_cancel(self):
        self.upload()
        installed = self.form("install", generation=self.fixture["b"]["generation"])
        self.assertTrue(installed["ok"], installed)
        self.assertTrue(installed["status"]["pending_reboot"])
        self.assertEqual(installed["status"]["running"], self.fixture["a"]["generation"])
        self.assertFalse(self.reboot_marker.exists())
        self.assertTrue(self.form("cancel-pending")["ok"])
        self.assertFalse(self.store.inspect()["pending_reboot"])
        self.form("install", generation=self.fixture["b"]["generation"])
        self.reboot_boundary()
        rolled = self.form("rollback")
        self.assertTrue(rolled["ok"], rolled)
        self.assertEqual(rolled["status"]["selected"], self.fixture["a"]["generation"])
        self.assertFalse(self.reboot_marker.exists())
        self.assertTrue(self.form("reboot")["ok"])
        self.assertFalse(self.form("reboot")["ok"], "A second request must not schedule another reboot")
        self.assertFalse(self.form("cancel-pending")["ok"], "Queued reboot must pin its selected generation")
        deadline = time.monotonic() + 5
        while not self.reboot_marker.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.reboot_marker.read_text(), "reboot\n")
        self.assertEqual(player_data(self.fixture["state"]), self.before)

    def test_bad_requests_do_not_change_selection_or_reboot(self):
        before = self.selection.read_bytes()
        self.assertFalse(self.form("reboot")["ok"], "Reboot requires a pending selection")
        self.assertFalse(self.form("recover-factory", token="0" * 48)["ok"])
        body = urlencode({"action": "recover-factory", "csrf_token": self.token}).encode()
        _, rejected = self.request("POST", body, extra={"HTTP_ORIGIN": "https://outside.test"})
        self.assertFalse(json.loads(rejected)["ok"])
        for data, kind, extra in ((body, "text/plain", {}), (body + b"&action=reboot", "application/x-www-form-urlencoded", {}),
                                  (b"", "application/octet-stream", {"CONTENT_LENGTH": str(64 * 1024 * 1024 + 50)})):
            _, rejected = self.request("POST", data, kind, extra)
            self.assertFalse(json.loads(rejected)["ok"])
        self.request(extra={"QUERY_STRING": "action=reboot&csrf_token=" + self.token})
        self.assertEqual(self.selection.read_bytes(), before)
        self.assertFalse(self.reboot_marker.exists())
        self.assertEqual(player_data(self.fixture["state"]), self.before)

    def test_truncated_upload_preserves_running_release(self):
        before = self.selection.read_bytes()
        full = (self.token + "\n").encode() + self.fixture["b"]["bundle"].read_bytes()
        _, content = self.request("POST", full[:-20], "application/octet-stream", {"CONTENT_LENGTH": str(len(full))})
        self.assertFalse(json.loads(content)["ok"])
        self.assertEqual(self.selection.read_bytes(), before)
        self.assertEqual(self.store.inspect()["running"], self.fixture["a"]["generation"])
        self.assertEqual(list((self.fixture["state"] / "updates/staging").iterdir()), [])
        self.assertFalse(self.reboot_marker.exists())

    def test_recovery_works_without_player_web_helpers(self):
        self.env.update(SENDSPIN_CONFIG_TOOL="/missing/config", SENDSPIN_SERVICE="/missing/service",
                        SENDSPIN_PLAYER="/missing/player")
        _, page = self.request()
        self.assertIn(b"test-A", page)
        self.assertIn(b"/cgi-bin/sendspin-update.cgi", page)
        self.assertTrue(self.upload()["ok"])
        self.assertTrue(self.form("install", generation=self.fixture["b"]["generation"])["ok"])
        self.assertTrue(self.form("recover-factory")["ok"])
        self.assertEqual(self.store.inspect()["selected"], self.fixture["a"]["generation"])
