import gzip
import hashlib
import io
import json
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pcp_sendspin import cpp_builder


def archive(files):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for path, data in files.items():
            raw = data.encode()
            member = tarfile.TarInfo("upstream/" + path)
            member.size = len(raw)
            tar.addfile(member, io.BytesIO(raw))
    return gzip.compress(buffer.getvalue(), mtime=0)


class ExactPatchTests(unittest.TestCase):
    def test_player_builder_rejects_offset_before_configure(self):
        # A patch can succeed with --fuzz=0 and still have moved to another line.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cache = root / "cache"
            cache.mkdir()
            patch_file = root / "gain.patch"
            patch_file.write_text("--- a/gain\n+++ b/gain\n@@ -1 +1 @@\n-old\n+new\n")
            inputs = []
            for name in ("cli", "flac_ogg", "micro_flac", "micro_opus", "ogg", "opus"):
                path = root / "fixture.tar.gz"
                path.write_bytes(archive({"gain": "inserted\nold\n"}))
                digest = cpp_builder.sha256(path)
                path.replace(cache / (digest + ".tar.gz"))
                inputs.append({"name": name, "kind": "source", "sha256": digest})
            lock = dict(appliance_version="v1", inputs=inputs,
                        patches=[dict(source="cli", path=str(patch_file))], builder_image="fixture")
            with patch.dict("os.environ", PCP_CPP_CACHE=str(cache)):
                with self.assertRaisesRegex(RuntimeError, r"offset"):
                    try:
                        cpp_builder.build("v1", root / "out", lock)
                    except KeyError as e:
                        self.fail(f"builder accepted the offset and continued into configure: {e}")

    def test_only_the_frozen_archive_member_is_exposed_to_validation(self):
        # Stand in for the ARM64 compiler/reader; extraction, freezing, packaging and
        # the docker mount plan are real. No fixture executable runs on the host.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "cache"
            cache.mkdir()
            raw = archive({"input": "fixture\n"})
            digest = hashlib.sha256(raw).hexdigest()
            (cache / (digest + ".tar.gz")).write_bytes(raw)
            rows = [dict(name=name, kind="source", sha256=digest) for name in
                    ("cli", "flac_ogg", "micro_flac", "micro_opus", "ogg", "opus", "cmake",
                     "sdk", "arduinojson", "ixwebsocket", "noise_c")]
            lock = dict(appliance_version="v1", inputs=rows, patches=[], builder_image="fixture",
                        cli_revision="c"*40, sdk_tag="v1.0.0")
            observed = {}
            build_mounts = []

            def docker(argv, **kwargs):
                mounts = [argv[i + 1].split(":") for i, v in enumerate(argv) if v == "-v"]
                command = argv[argv.index("fixture") + 1:]
                if "--build" in command:
                    work = next(Path(m[0]) for m in mounts if m[1] == "/work")
                    (work / "compiled").mkdir()
                    (work / "compiled/sendspin-cli").write_bytes(b"fixture executable")
                    build_mounts.extend(Path(m[0]) for m in mounts if m[-1] != "ro")
                elif command[0].endswith("readelf") or "--version" in command:
                    self.assertTrue(all(m[-1] == "ro" for m in mounts),
                                    "inspector/version sandbox has a writable host mount")
                    for m in mounts:
                        self.assertFalse(any(Path(m[0]).is_relative_to(p) for p in build_mounts),
                                         "inspector uses files from the writable compilation tree")
                    target = command[-1] if "--version" not in command else command[0]
                    file = next(Path(m[0]) for m in mounts if m[1] == target)
                    observed[target, command[0]] = file.read_bytes()
                    return "sendspin-cli 1+cccccccc\nsendspin-cpp v1.0.0\n" if "--version" in command else "AArch64\n"
                return subprocess.CompletedProcess(argv, 0, "audio backends: null, stdout, alsa\nmDNS: dns_sd\n", "")

            out = root / "out"
            with patch.dict("os.environ", PCP_CPP_CACHE=str(cache)), \
                 patch.object(subprocess, "run", side_effect=docker), \
                 patch.object(subprocess, "check_output", side_effect=docker):
                cpp_builder.build("v1", out, lock)
            with tarfile.open(out / (cpp_builder.BINARY + "-v1.tar.gz")) as packed:
                member = packed.extractfile(cpp_builder.BINARY).read()
            self.assertEqual(list(observed.values()), [member, member])
            self.assertEqual(member, b"fixture executable")


def published(tag, *, draft=False, prerelease=False):
    return dict(tag_name=tag, draft=draft, prerelease=prerelease)


class DiscoveryTests(unittest.TestCase):
    def test_numeric_discovery_and_explicit_revisions(self):
        from pcp_sendspin.release_candidate import choose_release
        upstream = [published("v1.0.2"), published("v1.0.10"), published("v9.0.0", draft=True),
                    published("v8.0.0", prerelease=True)]
        latest = "cpp-cli-v1.0.10-pcp.1-web-updates.1"
        self.assertEqual(choose_release("discover", upstream, [], None), latest)
        self.assertIsNone(choose_release("discover", upstream, [published(latest)], None))
        self.assertIsNone(choose_release("discover", [published("v1.0.1")], [], None))
        # A published version name cannot establish that today's Git tag still
        # denotes the player used in that release (e.g. a moved upstream tag).
        with self.assertRaisesRegex(ValueError, "immutable"):
            choose_release("revision", upstream, [published(latest)], 10)
        self.assertEqual(choose_release("revision", [published("v1.0.1")], [], 10),
                         "cpp-cli-v1.0.1-pcp.1-web-updates.10")
        with self.assertRaisesRegex(ValueError, "newer"):
            choose_release("revision", upstream, [published(latest)], 1)

    def test_dynamic_compile_failure_reports_bounded_diagnostic_after_cleanup(self):
        from pcp_sendspin.release_candidate import derive_player
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            source = work / "source"
            (source / "pcp_sendspin").mkdir(parents=True)
            (source / "stamp.patch").write_text('-pcp.1+ee76f35f"')
            lock = dict(cli_revision="c"*40, appliance_version="v2-pcp.1",
                        patches=[dict(source="cli", path="stamp.patch")])
            (source / "pcp_sendspin/cpp_builder.py").write_text(
                "import sys; from pathlib import Path\n"
                "out=Path(sys.argv[2]); out.mkdir()\n"
                "(out/'compile.log').write_bytes(b'noise'*8000+b'\\nunit.cpp: missing symbol\\x1b\\n::note:: ##[note]')\n"
                "sys.exit(2)\n")
            with self.assertRaisesRegex(RuntimeError, "unit.cpp: missing symbol") as raised:
                try:
                    derive_player(source, lock, work, work / "cache")
                except subprocess.CalledProcessError as e:
                    self.fail(f"lost compiler diagnostic: {e}")
        self.assertLess(len(str(raised.exception)), 10000)
        self.assertNotIn("\x1b", str(raised.exception))
        self.assertNotIn("::", str(raised.exception))
        self.assertNotIn("##[", str(raised.exception))

    def test_revision_cannot_repin_a_previously_published_dynamic_player(self):
        from pcp_sendspin import release_candidate as candidate
        # The public listing identifies the previously published appliance, not
        # its immutable source. Today's CLI tag now resolves to another commit.
        def metadata(repo, endpoint):
            if endpoint.startswith("releases?"):
                return [published("v1.0.2" if repo == candidate.CLI else "cpp-cli-v1.0.2-pcp.1-web-updates.1")]
            if repo == candidate.CLI and endpoint == "git/ref/tags/v1.0.2":
                return dict(ref="refs/tags/v1.0.2", object=dict(type="commit", sha="d"*40))
            self.fail(f"unexpected metadata request: {repo}/{endpoint}")

        with tempfile.TemporaryDirectory() as tmp, patch.object(candidate, "api", side_effect=metadata), \
             patch.object(candidate, "fetch", side_effect=AssertionError("unproven revision downloaded an input")):
            out = Path(tmp) / "revision"
            with self.assertRaisesRegex(ValueError, "immutable"):
                candidate.prepare("revision", out, 2)
            self.assertEqual(list(out.iterdir()), [])

    def test_resolve_changed_cli_and_sdk_without_changing_other_pins(self):
        from pcp_sendspin.release_candidate import resolve_inputs
        old_cli = 'project(sendspin-cpp-cli\n    VERSION 1.0.1\n)\nset(SENDSPIN_GIT_TAG "v0.10.0" CACHE STRING "tag")\n'
        new_cli = old_cli.replace("1.0.1", "1.0.2").replace("v0.10.0", "v0.11.0")
        sdk = {"cmake/host.cmake": "find_package(Threads REQUIRED)\n"}
        old = [archive({"CMakeLists.txt": old_cli}), archive(sdk)]
        new = [archive({"CMakeLists.txt": new_cli}), archive({**sdk, "src/player.cpp": "// release\n"})]
        repos = ["Sendspin/sendspin-cpp-cli", "Sendspin/sendspin-cpp"]
        rows = [dict(name=name, revision="a"*40, url=f"https://codeload.github.com/{repo}/tar.gz/" + "a"*40,
                     kind="source", sha256=hashlib.sha256(raw).hexdigest())
                for name, repo, raw in zip(("cli", "sdk"), repos, old)]
        lock = dict(cli_revision="a"*40, sdk_revision="a"*40, sdk_tag="v0.10.0",
                    upstream_release_label="v1.0.1", inputs=rows + [dict(name="unchanged")])
        urls = {r["url"]: data for r, data in zip(rows, old)}
        urls.update({r["url"].replace("a"*40, "b"*40): data for r, data in zip(rows, new)})
        refs = {(repos[0], "v1.0.2"): "b"*40, (repos[1], "v0.11.0"): "b"*40}
        with tempfile.TemporaryDirectory() as tmp:
            changed = resolve_inputs(lock, "v1.0.2", Path(tmp), lambda r, t: refs[r, t], urls.__getitem__)
            self.assertEqual(changed["sdk_tag"], "v0.11.0")
            self.assertEqual(changed["inputs"][0]["sha256"], hashlib.sha256(new[0]).hexdigest())
            self.assertEqual(changed["inputs"][1]["sha256"], hashlib.sha256(new[1]).hexdigest())
            self.assertEqual(changed["inputs"][2:], [dict(name="unchanged")])
            self.assertEqual(lock["cli_revision"], "a"*40)
            for bad, reason in [(new_cli.replace("v0.11.0", "main"), "SDK pin"),
                                (new_cli + "include(new_download.cmake)\n", "dependency")]:
                urls[rows[0]["url"].replace("a"*40, "b"*40)] = archive({"CMakeLists.txt": bad})
                with tempfile.TemporaryDirectory() as fresh, self.assertRaisesRegex(ValueError, reason):
                    resolve_inputs(lock, "v1.0.2", Path(fresh), lambda r, t: refs[r, t], urls.__getitem__)

    def test_trial_emits_only_build_closure_and_pinned_buildable_profile(self):
        from pcp_sendspin import build
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "trial"
            command = ["python3", "-B", "-m", "pcp_sendspin.release_candidate",
                       "--mode", "trial", "--output", str(out)]
            run = subprocess.run(command, cwd=root, text=True, capture_output=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            record = json.loads((out / "candidate.json").read_text())
            self.assertEqual(record["release"], "cpp-cli-v1.0.1-pcp.1-web-updates.3")
            self.assertEqual(record["profile"], "pcp-11.1.0-sendspin-cpp-cli-web-updates.3")
            self.assertEqual(record["archive_sha256"], "f92aeb5c2db4c585c7494b4ed2cecb17c729c598ffeae66355c361b8de111daf")
            source = out / "source"
            self.assertEqual((source / "config/update-public-key.pem").read_bytes(),
                             (root / "config/update-public-key.pem").read_bytes())
            closure = build.rebuild_source_paths(build.RELEASES[record["profile"]])
            self.assertEqual({p.relative_to(source) for p in source.rglob("*") if p.is_file()},
                             {p.relative_to(root) for p in closure if p.is_file()})
            subprocess.run(["python3", "-B", "-c",
                            "from pcp_sendspin import build as b; p=b.RELEASES[b.build_parser().parse_args([]).profile]; "
                            "b.verify_release_patch_provenance(p); assert p.buildable_with_current_overlays"],
                           cwd=source, check=True)

    def test_isolated_new_cli_profile_binds_derived_archive_and_source_lock(self):
        from pcp_sendspin import build, release_candidate as candidate
        profile = build.RELEASES[candidate.BASE_PROFILE]
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source"
            candidate.copy_source(profile, source)
            lock_path = source / "pcp_sendspin/cpp_inputs.json"
            lock = json.loads(lock_path.read_text())
            lock.update(appliance_version="v1.0.2-pcp.1", cli_revision="1" * 40, sdk_revision="2" * 40)
            lock_path.write_text(json.dumps(lock))
            release = "cpp-cli-v1.0.2-pcp.1-web-updates.1"
            name = "pcp-11.1.0-sendspin-" + release
            candidate.install_profile(source, profile, name, release, lock, "b" * 64, "a" * 64)
            metadata = subprocess.check_output(["python3", "-B", "-c",
                "import json; from dataclasses import asdict; from pcp_sendspin import build as b; "
                "p=b.RELEASES[b.build_parser().parse_args([]).profile]; b.verify_release_patch_provenance(p); "
                "print(json.dumps(asdict(p)))"], cwd=source, text=True)
            emitted = json.loads(metadata)
            self.assertEqual((emitted["name"], emitted["artifact_version"], emitted["sendspin_version"]),
                             (name, release, "v1.0.2-pcp.1"))
            self.assertEqual((emitted["sendspin_binary_sha256"], emitted["sendspin_sha256"]), ("b"*64, "a"*64))
            self.assertEqual(emitted["sendspin_library_revision"], "2"*40)
            self.assertEqual(json.loads(subprocess.check_output([source / profile.image_builder_path, "--print-inputs"],
                                                                 text=True))["profile"], name)
