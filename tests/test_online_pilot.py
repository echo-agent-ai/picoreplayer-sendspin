"""The replaceable settings page is the entry point; recovery stays available offline."""

from html.parser import HTMLParser
import json
from pathlib import Path
import runpy
import tempfile
import unittest

import test_cgi
from update_fixture import COMPATIBILITY, ROOT, make_bundle


class InitialControls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.buttons = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "button" and attrs.get("id", "").startswith("online-"):
            self.buttons[attrs["id"]] = attrs


class OnlinePilotTests(unittest.TestCase):
    def test_bootstrap_pilot_binds_inspected_payloads_to_reviewed_generation(self):
        prepare = runpy.run_path(str(ROOT / "scripts/verify-web-updates.py"))["prepare_inspected_bootstrap"]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            inspected = root / "inspection"
            original = make_bundle(inspected, "reviewed-B")
            trust = inspected / "bootstrap/usr/local/share/pcp-sendspin-updater/trust.json"
            trust.parent.mkdir(parents=True)
            reviewed = original["generation"]
            trust.write_text(json.dumps({"compatibility": COMPATIBILITY, "factory": reviewed}))
            receipt = inspected / "inspection.json"
            receipt.write_text(json.dumps({"factory_generation": reviewed}))
            fixture = prepare(root / "good", inspected)
            self.assertEqual(fixture["b"]["generation"], reviewed)
            self.assertEqual(fixture["b"]["manifest"], original["manifest"])
            self.assertNotEqual(fixture["a"]["generation"], reviewed)
            self.assertNotEqual(fixture["a"]["public_key"].read_bytes(), original["public_key"].read_bytes())

            # A different valid TCZ still has valid ownership and size; it must
            # not stand in for the one whose canonical manifest was reviewed.
            inspected.joinpath("web.tcz").write_bytes(fixture["a"]["web"].read_bytes())
            with self.assertRaisesRegex(ValueError, "reviewed factory generation"):
                prepare(root / "swapped", inspected)

    def test_running_page_offers_online_check_and_manual_recovery(self):
        appliance = test_cgi.SendspinCgiTests()
        appliance.setUp()
        self.addCleanup(appliance.tearDown)
        html = appliance.run_cgi().stdout.lower()
        self.assertIn('href="/cgi-bin/sendspin-update.cgi"', html)
        self.assertTrue("check for updates" in html,
                        "Running Sendspin page has recovery but no Check for updates control")
        controls = InitialControls()
        controls.feed(html)
        self.assertIn("disabled", controls.buttons["online-check"], "Wait for local protected status")
        for action in ("download", "install", "cancel", "reboot"):
            button = controls.buttons["online-" + action]
            self.assertEqual(button["type"], "button")
            self.assertTrue("disabled" in button or "hidden" in button,
                            f"Unverified page offers {action} before its initial status")
