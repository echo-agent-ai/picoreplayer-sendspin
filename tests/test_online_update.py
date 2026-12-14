import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from urllib.parse import urlencode

import test_cgi
from update_fixture import ROOT, UPDATER, make_bundle, player_data, seed_store


LIB = ROOT / "overlay/runtime/usr/local/share/pcp-sendspin"
CGI = ROOT / "overlay/www/var/www/cgi-bin/sendspin-online.cgi"
PREFIX = "cpp-cli-v1.0.1-pcp.1-web-updates."
REPO = "https://github.com/echo-agent-ai/picoreplayer-sendspin/releases/download/"


def release(revision, size=8192):
    tag = PREFIX + revision
    name = "piCorePlayer11.1.0-sendspin-" + tag + "-arm64.pcpsu"
    return {"draft": False, "prerelease": False, "tag_name": tag,
            "assets": [{"name": name, "size": size, "state": "uploaded",
                        "browser_download_url": REPO + tag + "/" + name}]}


class OnlineUpdateTests(unittest.TestCase):
    def online(self):
        sys.path[:0] = [str(LIB), str(UPDATER), str(ROOT / "pcp_sendspin")]
        import online
        return online

    def test_settings_offer_check_and_keep_offline_recovery(self):
        harness = test_cgi.SendspinCgiTests()
        harness.setUp()
        self.addCleanup(harness.tearDown)
        page = harness.run_cgi().stdout
        self.assertIn('href="/cgi-bin/sendspin-update.cgi"', page)
        self.assertTrue('id="online-check"' in page, "No Check for updates control on Sendspin settings")
        # A failed status GET must never leave a usable Install or Reboot button.
        buttons = {}
        class Controls(HTMLParser):
            def handle_starttag(self, name, attributes):
                attrs = dict(attributes)
                if name == "button" and attrs.get("id", "").startswith("online-"):
                    buttons[attrs["id"]] = attrs
        Controls().feed(page)
        for action in ("download", "install", "cancel", "reboot"):
            self.assertIn("hidden", buttons["online-" + action])
            self.assertIn("disabled", buttons["online-" + action])

    def test_choose_only_stable_unambiguous_newer_matching_asset(self):
        choose = self.online().choose_release
        rows = [release("9"), release("10"), dict(release("11"), draft=True),
                dict(release("12"), prerelease=True), release("010")]
        self.assertEqual(choose(rows, PREFIX + "9")["release"], PREFIX + "10")
        self.assertIsNone(choose(rows, PREFIX + "10"))
        for bad in [dict(release("11")["assets"][0], browser_download_url="https://elsewhere.test/asset"),
                    dict(release("11")["assets"][0], size=64 * 1024 * 1024 + 1)]:
            with self.assertRaises(ValueError):
                choose([dict(release("11"), assets=[bad])], PREFIX + "9")
        with self.assertRaises(ValueError):
            choose([release("11"), release("11")], PREFIX + "9")

    def test_signed_download_requires_expected_version_and_complete_payload(self):
        online = self.online()
        with tempfile.TemporaryDirectory() as work:
            fixture = seed_store(Path(work))
            from store import Store
            store = Store(*(str(fixture[k]) for k in ("state", "run", "trust")))
            before = store.boot_select()
            private = player_data(fixture["state"])
            signed = make_bundle(Path(work) / "new", PREFIX + "10", keys=fixture["keys"])
            data = signed["bundle"].read_bytes()
            for body, tag in [(data, PREFIX + "11"), (data[:-20], PREFIX + "10"),
                              (data[:-1] + bytes([data[-1] ^ 1]), PREFIX + "10")]:
                with self.assertRaises(ValueError):
                    online.receive_release(store, io.BytesIO(body), len(data), tag)
                self.assertEqual(store.inspect(), before)
            generation = online.receive_release(store, io.BytesIO(data), len(data), PREFIX + "10")
            self.assertEqual(generation, signed["generation"])
            self.assertEqual(store.inspect()["selected"], before["running"])
            self.assertEqual(player_data(fixture["state"]), private)

    def test_protected_cgi_rejects_bad_requests_before_network(self):
        with tempfile.TemporaryDirectory() as work:
            fixture = seed_store(Path(work))
            from store import Store
            store = Store(*(str(fixture[k]) for k in ("state", "run", "trust")))
            before = store.boot_select()
            env = dict(os.environ, SENDSPIN_UPDATE_STATE_ROOT=str(fixture["state"]),
                       SENDSPIN_UPDATE_TRUST_ROOT=str(fixture["trust"]), SENDSPIN_UPDATE_RUN_ROOT=str(fixture["run"]),
                       SENDSPIN_UPDATE_CODE_ROOT=str(UPDATER), SENDSPIN_UPDATE_PYTHON=sys.executable,
                       SENDSPIN_ONLINE_HELPER=str(LIB / "online.py"), PYTHONDONTWRITEBYTECODE="1",
                       PYTHONPATH=str(ROOT / "pcp_sendspin"), HTTP_HOST="pcp.test")

            def request(method="GET", fields=None, **extra):
                body = urlencode(fields or {}).encode()
                result = subprocess.run([CGI], input=body, capture_output=True, check=True,
                                        env=dict(env, REQUEST_METHOD=method, CONTENT_LENGTH=str(len(body)),
                                                 CONTENT_TYPE="application/x-www-form-urlencoded", **extra), timeout=10)
                head, body = result.stdout.split(b"\r\n\r\n", 1)
                self.assertIn(b"Cache-Control: no-store", head)
                return json.loads(body)

            initial = request()
            self.assertEqual(initial["status"]["running"], before["running"])
            fields = {"action": "check", "csrf_token": initial["csrf_token"]}
            self.assertFalse(request("POST", fields, HTTP_ORIGIN="https://elsewhere.test")["ok"])
            self.assertFalse(request("POST", dict(fields, csrf_token="0" * 48))["ok"])
            self.assertFalse(request("POST", dict(fields, action="download", url="https://elsewhere.test"))["ok"])
            self.assertFalse(request("POST", dict(fields, action="install"))["ok"])
            self.assertEqual(store.inspect(), before)
