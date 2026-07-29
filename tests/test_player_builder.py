import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


BUILDER = Path(__file__).resolve().parents[1] / "scripts/build-sendspin-player.sh"


class SendspinPlayerBuilderTests(unittest.TestCase):
    def test_reports_fully_pinned_clean_room_inputs(self):
        result = subprocess.run(
            [str(BUILDER), "--print-inputs"],
            check=True,
            capture_output=True,
            text=True,
        )

        inputs = json.loads(result.stdout)
        self.assertRegex(inputs["builder_image"], r"@sha256:[0-9a-f]{64}$")
        self.assertRegex(inputs["go"]["sha256"], r"^[0-9a-f]{64}$")
        self.assertTrue(inputs["go"]["url"].startswith("https://"))
        self.assertEqual(len(inputs["native_inputs"]), 2)
        for native_input in inputs["native_inputs"]:
            self.assertRegex(native_input["sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(native_input["url"].startswith("https://"))
        self.assertEqual({source["name"] for source in inputs["sources"]}, {
            "sendspin-go",
            "sendspin-go-cli",
        })
        for source in inputs["sources"]:
            self.assertRegex(source["revision"], r"^[0-9a-f]{40}$")
            self.assertRegex(source["patch_sha256"], r"^[0-9a-f]{64}$")
        environment = inputs["environment"]
        self.assertEqual(environment["CGO_ENABLED"], "1")
        self.assertEqual(environment["GOARCH"], "arm64")
        self.assertEqual(environment["GOARM64"], "v8.0")
        self.assertIn("-O2 -g", environment["CGO_CFLAGS"])
        self.assertTrue(environment["trimpath"])
        self.assertFalse(environment["buildvcs"])

    def test_rejects_invalid_version_before_running_container(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            marker = root / "docker-called"
            fake_docker = root / "docker"
            fake_docker.write_text(
                "#!/bin/sh\n"
                f"touch {marker}\n"
                "exit 0\n"
            )
            fake_docker.chmod(0o755)
            env = os.environ.copy()
            env["PATH"] = f"{root}:{env['PATH']}"

            for invalid in ("not/a/version", "v1/../../escape", "v1 -X bad", "v1\nbad"):
                with self.subTest(version=invalid):
                    result = subprocess.run(
                        [str(BUILDER), invalid, str(root / "output")],
                        capture_output=True,
                        text=True,
                        env=env,
                    )
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("usage", result.stderr)
            self.assertFalse(marker.exists())

    def test_rejects_relative_output_directory(self):
        result = subprocess.run(
            [str(BUILDER), "v0.1.1-test", "relative-output"],
            capture_output=True,
            text=True,
        )

        self.assertEqual(result.returncode, 2)
        self.assertIn("absolute", result.stderr)


if __name__ == "__main__":
    unittest.main()
