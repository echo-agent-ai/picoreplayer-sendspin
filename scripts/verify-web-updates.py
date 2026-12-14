#!/usr/bin/env python3
"""Reproducible, network-isolated updater checks on the exact retained pCP runtime."""

import argparse
import gzip
import hashlib
import json
import lzma
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]
IMAGE = "python@sha256:b4932937ea279bd16ddec18a0032569086dc5572512097c9670f559729be8b0c"
BROWSER_IMAGE = "mcr.microsoft.com/playwright@sha256:b27e719ecbfef153e13fd24e8341736733bf2658b229677eb21ff57ff5d7fb29"
BROWSER_PACKAGE_SHA256 = "6b63fdf41725afb924880728d39cf560d770f785a861d18c15611e99dd3172bd"


def prepare_appliance(work, artifacts, payload_root=None, release_dir=None, previous_root=None):
    """Signed A/B generations made from the production player and current overlays."""
    from pcp_sendspin import build
    from pcp_sendspin.bootstrap import compatibility_record
    from pcp_sendspin.update_bundle import verify_update_bundle, write_update_bundle
    from update_fixture import make_keypair

    profile = build.RELEASES[build.build_parser().parse_args([]).profile]
    keys = None if previous_root else make_keypair(work / "keys")
    compatibility = compatibility_record(profile, build.runtime_input_lock(profile))
    fixtures = {"state": work / "state"}
    fixtures["state"].mkdir()
    for label in ("A", "B"):
        root = work / label
        runtime, web = root / "runtime", root / "web"
        if previous_root:
            directory = artifacts / "releases/cpp-web-updates.1/image" if label == "A" else release_dir
            public = previous_root / "bootstrap/usr/local/share/pcp-sendspin-updater/update-public-key.pem"
            source, = directory.glob("*.pcpsu")
            root.mkdir()
            bundle = root / "update.pcpsu"
            shutil.copyfile(source, bundle)
            record = verify_update_bundle(bundle, public, compatibility)
            for role in ("runtime", "web"):
                archive = root / (role + ".tcz")
                shutil.copyfile((previous_root if label == "A" else payload_root) / archive.name, archive)
                if build.sha256_file(archive) != record["manifest"][role + "_sha256"]:
                    raise ValueError(f"{label} {role} differs from signed payload")
                subprocess.run(["unsquashfs", "-d", root / role, archive], check=True, stdout=subprocess.DEVNULL)
            fixtures[label.lower()] = dict(record, bundle=bundle, public_key=public, compatibility=compatibility)
            continue
        shutil.copytree((payload_root / "runtime") if payload_root else ROOT / "overlay/runtime", runtime)
        shutil.copytree((payload_root / "www") if payload_root else ROOT / "overlay/www", web)
        if not payload_root:
            build.extract_sendspin_binary(artifacts / f"releases/cpp-web-updates.2/player/sendspin-cli-linux-arm64-{profile.sendspin_version}.tar.gz",
                                          profile, runtime / profile.runtime_binary_path)
            build.stamp_runtime_version(runtime, profile)
        if label == "A":
            (runtime / "usr/local/share/pcp-sendspin/release").write_text("test-A\n")
        for tree in (runtime, web):
            if payload_root and label == "B":
                shutil.copyfile(payload_root / (tree.name + ".tcz"), root / (tree.name + ".tcz"))
            else:
                build.build_squashfs(tree, root / (tree.name + ".tcz"))
        bundle = root / "update.pcpsu"
        record = write_update_bundle(root / "runtime.tcz", root / "web.tcz", bundle,
                                     "test-" + label, compatibility, *keys)
        fixtures[label.lower()] = dict(record, bundle=bundle, public_key=keys[1], compatibility=compatibility)
    return fixtures


def extract_micropython(archive, destination):
    data = gzip.decompress(archive.read_bytes())
    position = 0
    while position + 110 <= len(data):
        header = data[position:position + 110]
        if header[:6] not in (b"070701", b"070702"):
            raise ValueError("Unexpected pinned rootfs format")
        size, namesize = int(header[54:62], 16), int(header[94:102], 16)
        name = data[position + 110:position + 110 + namesize - 1].decode()
        body = (position + 110 + namesize + 3) & ~3
        if name == "usr/bin/micropython":
            destination.write_bytes(data[body:body + size])
            destination.chmod(0o755)
            return
        if name == "TRAILER!!!":
            break
        position = (body + size + 3) & ~3
    raise ValueError("Pinned rootfs lacks MicroPython")


def prepare_online(work, artifacts, payload_root):
    """Boot the retained .2 appliance, changing its signing trust only in scratch."""
    from inspect_update_image import cpio_members
    from pcp_sendspin import build
    from pcp_sendspin.bootstrap import UPDATER_DIR, compatibility_record
    from pcp_sendspin.update_bundle import write_update_bundle
    from update_fixture import make_keypair

    profile = build.RELEASES[build.build_parser().parse_args([]).profile]
    prefix = "cpp-cli-v1.0.1-pcp.1-web-updates."
    if profile.artifact_version != prefix + "3":
        raise ValueError("This first-upload pilot requires the .3 candidate")
    release_dir = artifacts / "releases/cpp-web-updates.2/image"
    manifest_path, = release_dir.glob("*.manifest.json")
    build.verify_sha256(manifest_path, "86d7bc83e3ca98e7b4584d2aecde517d84997bed823f1a08decb1ea933817842",
                        "Retained .2 manifest")
    old = json.loads(manifest_path.read_text())
    image = release_dir / old["output"]["compressed_name"]
    build.verify_sha256(image, old["output"]["compressed_sha256"], "Retained .2 image")
    partition = old["partition"]
    filesystem = work / "previous.ext4"
    with lzma.open(image) as stream:
        stream.seek(partition["start_sector"] * partition["sector_size"])
        filesystem.write_bytes(stream.read(partition["sector_count"] * partition["sector_size"]))
    bundle_dir = "/tce/sendspin/updates/releases/" + old["updater"]["factory_generation"]
    archive = work / "previous-bootstrap.gz"
    build.debugfs_dump(filesystem, "/tce/pcp-sendspin-bootstrap.gz", archive)
    build.verify_sha256(archive, old["updater"]["bootstrap_sha256"], "Retained .2 bootstrap")
    for path, (mode, body) in cpio_members(archive.read_bytes()).items():
        target = work / "bootstrap" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        target.chmod(mode)
    compatibility = compatibility_record(profile, build.runtime_input_lock(profile))
    if compatibility != old["updater"]["compatibility"]:
        raise ValueError("Candidate compatibility differs from the original .2 card")
    keys = make_keypair(work / "keys")
    fixtures = {"state": work / "state"}
    fixtures["state"].mkdir()
    for label, revision in [("A", "2"), ("B", "3"), ("C", "4")]:
        directory = work / label
        directory.mkdir()
        for role, name in (("runtime", "pcp-sendspin.tcz"), ("web", "pcp-sendspin-www.tcz")):
            tcz = directory / (role + ".tcz")
            if label == "A":
                build.debugfs_dump(filesystem, bundle_dir + "/" + name, tcz)
                build.verify_sha256(tcz, old["extensions"][name], name)
            elif label == "B" and payload_root:
                shutil.copyfile(payload_root / tcz.name, tcz)
            elif label == "C" and role == "web":
                shutil.copyfile(work / "B" / tcz.name, tcz)
            else:
                # Construct .3 exactly like build_image. C differs only by its
                # installed release stamp; it is never signed with production trust.
                tree = directory / (role + "-source")
                if label == "C":
                    shutil.copytree(work / "B/runtime", tree)
                    (tree / "usr/local/share/pcp-sendspin/release").write_text(prefix + revision + "\n")
                else:
                    shutil.copytree(ROOT / "overlay" / ("www" if role == "web" else "runtime"), tree)
                    if role == "runtime":
                        shutil.copy2(work / "A/runtime" / profile.runtime_binary_path, tree / profile.runtime_binary_path)
                        build.stamp_runtime_version(tree, profile)
                build.build_squashfs(tree, tcz)
            subprocess.run(["unsquashfs", "-d", directory / role, tcz], check=True, stdout=subprocess.DEVNULL)
        release = prefix + revision
        if (directory / "runtime/usr/local/share/pcp-sendspin/release").read_text().strip() != release:
            raise ValueError(f"{label}: packaged release stamp differs from the manifest")
        bundle = directory / "update.pcpsu"
        signed = write_update_bundle(directory / "runtime.tcz", directory / "web.tcz", bundle,
                                     release, compatibility, *keys)
        fixtures[label.lower()] = dict(signed, bundle=bundle, public_key=keys[1], compatibility=compatibility)
    trust = work / "bootstrap" / UPDATER_DIR
    shutil.copyfile(keys[1], trust / "update-public-key.pem")
    # Signature is detached, so the digest of A's original manifest is still its factory ID.
    if fixtures["a"]["generation"] != old["updater"]["factory_generation"]:
        raise ValueError("A is not the .2 factory generation")
    keys[0].unlink()
    build.debugfs_dump(filesystem, "/tce/optional/curl.tcz", work / "curl.tcz")
    subprocess.run(["unsquashfs", "-d", work / "curl", work / "curl.tcz"], check=True, stdout=subprocess.DEVNULL)
    return fixtures


def prepare_inspected_bootstrap(work, payload_root):
    """Make a disposable A → inspected B upgrade without changing B's manifest."""
    from pcp_sendspin.bootstrap import UPDATER_DIR
    from pcp_sendspin.update_bundle import write_update_bundle
    from update_fixture import make_bundle, make_keypair

    trust = json.loads((payload_root / "bootstrap" / UPDATER_DIR / "trust.json").read_text())
    reviewed = json.loads((payload_root / "inspection.json").read_text())["factory_generation"]
    compatibility = trust["compatibility"]
    runtime, web = payload_root / "runtime.tcz", payload_root / "web.tcz"
    release = subprocess.check_output(
        ["unsquashfs", "-cat", runtime, "usr/local/share/pcp-sendspin/release"], text=True
    ).strip()
    keys = make_keypair(work / "keys")
    (work / "B").mkdir()
    bundle = work / "B/update.pcpsu"
    b = write_update_bundle(runtime, web, bundle, release, compatibility, *keys)
    if b["generation"] != reviewed or trust["factory"] != reviewed:
        raise ValueError("Inspected payload generation differs from the reviewed factory generation")
    a = make_bundle(work / "A", "test-A", keys=keys, compatibility=compatibility)
    if a["generation"] == reviewed:
        raise ValueError("Bootstrap pilot needs a distinct starting generation")
    keys[0].unlink()
    # Opaque stand-ins, not live player keys; update-bootstrap checks every byte
    # survives the complete receive, boot and rollback cycle.
    state = work / "state"
    (state / "cpp-state").mkdir(parents=True)
    (state / "cpp-state/state").write_bytes(b"opaque identity\x00trust\x01volume=23\x00mute=1")
    (state / "sendspin-cli.conf").write_bytes(b"name = unchanged-device\n")
    (state / "enabled").write_bytes(b"yes\n")
    (state / "sendspin-state.json").write_bytes(b'{"historical_go":true}\n')
    return {"a": a, "b": dict(b, bundle=bundle), "state": state}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("bundle", "core", "bootstrap", "ui", "pairing", "online", "image"), required=True)
    parser.add_argument("--artifacts-root", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--browser-tools", type=Path, default=ROOT / "build/web-updates/browser-tools")
    parser.add_argument("--browser-shell", type=Path, help="Reuse a local ARM64 Chromium headless shell and Node in the isolated container")
    parser.add_argument("--release-dir", type=Path)
    parser.add_argument("--payload-root", type=Path, help="Use independently extracted final-image TCZs for the browser pilot")
    parser.add_argument("--previous-root", type=Path, help="Use the October updater and both real signed generations")
    args = parser.parse_args()
    if args.previous_root and (not args.payload_root or not args.release_dir or args.mode != "pairing"):
        parser.error("--previous-root requires --mode pairing, --payload-root and --release-dir")
    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    stock = args.artifacts_root.resolve() / "cpp-player/stock-inspection"
    sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
    if args.mode == "image":
        if args.release_dir is None:
            parser.error("--release-dir is required for image inspection")
        sys.path.insert(0, str(ROOT / "tests/fixtures"))
        from inspect_update_image import inspect_image
        result = inspect_image(args.release_dir.resolve(), args.artifacts_root.resolve(), args.work_dir.resolve())
        args.output.write_text(json.dumps(result, indent=2) + "\n")
        print(args.output.read_text())
        return
    from update_fixture import seed_store

    with tempfile.TemporaryDirectory(prefix="target-", dir=args.work_dir.resolve()) as directory:
        work = Path(directory)
        browser = args.mode in ("ui", "pairing", "online")
        if args.mode == "online":
            sys.path.insert(0, str(ROOT / "tests/fixtures"))
            fixtures = prepare_online(work, args.artifacts_root.resolve(), args.payload_root)
        elif browser:
            fixtures = prepare_appliance(work, args.artifacts_root.resolve(), args.payload_root,
                                         args.release_dir, args.previous_root)
        elif args.mode == "bootstrap" and args.payload_root:
            fixtures = prepare_inspected_bootstrap(work, args.payload_root)
        else:
            fixtures = seed_store(work)
        fixture = fixtures["a"]
        (work / "fixture.json").write_text(json.dumps({
            "A": fixture["generation"], "B": fixtures["b"]["generation"],
            **({"C": fixtures["c"]["generation"], "online_release": fixtures["c"]["manifest"]["release"]}
               if "c" in fixtures else {}),
            "from_release": fixture["manifest"]["release"], "to_release": fixtures["b"]["manifest"]["release"],
            "web_size": int(fixtures["b"]["manifest"]["web_size"]),
            "web_sha256": fixtures["b"]["manifest"]["web_sha256"],
            "compatibility": fixture["compatibility"]}))
        extract_micropython(stock / "rootfs-pCP64-16.1.gz", work / "micropython")
        bootstrap = browser or args.mode == "bootstrap"
        if bootstrap:
            from pcp_sendspin.bootstrap import prepare_bootstrap, bootstrap_archive, stage_factory
            from pcp_sendspin.build import debugfs_dump
            stock_tcz = work / "stock-web.tcz"
            debugfs_dump(stock / "partition.ext4", "/tce/optional/pcp-11.1.0-www.tcz", stock_tcz)
            subprocess.run(["unsquashfs", "-d", str(work / "stock-web"), str(stock_tcz)],
                           check=True, stdout=subprocess.DEVNULL)
            stock_web = work / "stock-web/var/www/cgi-bin"
            if browser:
                import tarfile
                debugfs_dump(stock / "partition.ext4", "/tce/mydata.tgz", work / "stock-mydata.tgz")
                with tarfile.open(work / "stock-mydata.tgz") as archive:
                    member = next(item for item in archive.getmembers()
                                  if item.name.lstrip("./") == "usr/local/etc/pcp/pcp.cfg" and item.isfile())
                    (work / "stock-pcp.cfg").write_bytes(archive.extractfile(member).read())
            if args.mode == "online":
                pass  # prepare_online extracted the old bootstrap and replaced its public key.
            elif args.previous_root:
                shutil.copytree(args.previous_root / "bootstrap", work / "bootstrap")
            elif args.payload_root:
                # Exercise delivered code/shared helpers, changing only fixture
                # trust identity and factory ID to match disposable A/B bundles.
                shutil.copytree(args.payload_root / "bootstrap", work / "bootstrap")
                trust = work / "bootstrap/usr/local/share/pcp-sendspin-updater"
                shutil.copyfile(fixture["public_key"], trust / "update-public-key.pem")
                (trust / "trust.json").write_text(json.dumps({"factory": fixture["generation"],
                                                              "compatibility": fixture["compatibility"]}))
            else:
                prepare_bootstrap(stock_web / "pcp-functions", stock_web / "diag_logs.cgi", work / "bootstrap",
                                  fixture["compatibility"], fixture["generation"], fixture["public_key"])
            archive = bootstrap_archive(work / "bootstrap")
            (work / "bootstrap.cpio").write_bytes(gzip.decompress(archive))
            stage_factory(fixture["bundle"], fixture["public_key"], fixture["compatibility"], work / "layout")
            for path in fixtures["state"].iterdir():
                if path.name == "updates":
                    continue
                target = work / "layout/tce/sendspin" / path.name
                if path.is_dir():
                    shutil.copytree(path, target)
                else:
                    shutil.copyfile(path, target)
            work.chmod(0o755)
        argv = ["docker", "run", "--rm", "--network", "none", "--pull", "never",
                "--user", "0:0" if bootstrap else f"{os.getuid()}:{os.getgid()}",
                "-v", f"{ROOT}:/project:ro", "-v", f"{work}:/work",
                "-v", f"{stock}/rootfs:/pcp:ro", "-v", f"{stock}/openssl:/stock-openssl:ro",
                "-v", f"{stock}/rootfs/lib/ld-linux-aarch64.so.1:/lib/ld-linux-aarch64.so.1:ro",
                "-v", f"{stock}/rootfs/bin/busybox:/bin/busybox:ro",
                "-v", f"{stock}/openssl/usr/local/bin/openssl:/usr/local/bin/openssl:ro",
                "-e", "LD_LIBRARY_PATH=/pcp/lib:/pcp/usr/lib:/stock-openssl/usr/local/lib"]
        if browser:
            package = args.browser_tools / "playwright-core-1.55.0.tgz"
            if hashlib.sha256(package.read_bytes()).hexdigest() != BROWSER_PACKAGE_SHA256:
                raise ValueError("Browser driver archive differs from the pinned fixture")
            # Re-extract the pinned driver rather than trusting a mutable install.
            import tarfile
            with tarfile.open(package) as archive:
                archive.extractall(work / "browser-tools", filter="data")
            argv += ["--cap-add", "SYS_PTRACE", "--shm-size", "256m",
                     "-v", f"{args.artifacts_root.resolve()}/cpp-player:/original-build/cpp-player:ro",
                     "-v", f"{args.artifacts_root.resolve()}/encrypted-player/venv:/original-build/encrypted-player/venv:ro",
                     "-v", f"{args.artifacts_root.resolve()}/cpp-player/runtime-packages-16:/packages:ro",
                     "-v", f"{stock}/libasound:/alsa:ro",
                     "--name", "pcp-update-pilot-" + str(os.getpid()),
                     IMAGE, "python3", "/project/tests/fixtures/update-appliance.py",
                     str(os.getuid()), str(os.getgid()), args.mode]
        else:
            argv += [IMAGE] + (["python3", "/project/tests/fixtures/update-bootstrap.py", str(os.getuid()), str(os.getgid())]
                              if bootstrap else ["/work/micropython", "/project/tests/fixtures/update-runtime.py", args.mode])
        if browser:
            name = "pcp-update-pilot-" + str(os.getpid())
            server = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                deadline = time.monotonic() + 40
                while not (work / "browser-ready").exists():
                    if server.poll() is not None:
                        stdout, stderr = server.communicate()
                        raise RuntimeError(stdout + stderr)
                    if time.monotonic() > deadline:
                        raise TimeoutError("Appliance did not become ready")
                    time.sleep(0.1)
                browser_image = BROWSER_IMAGE
                browser_args = []
                if args.browser_shell:
                    shell = args.browser_shell.resolve(strict=True)
                    node = Path(shutil.which("node")).resolve()
                    browser_image = IMAGE
                    browser_args = [
                        "-v", f"{node}:/usr/local/bin/node:ro", "-v", f"{shell.parent}:/browser:ro",
                        "-v", "/usr/lib/aarch64-linux-gnu:/usr/lib/aarch64-linux-gnu:ro",
                        "-v", "/usr/share/fonts:/usr/share/fonts:ro",
                        "-e", f"CHROMIUM_SHELL=/browser/{shell.name}",
                    ]
                browser_run = subprocess.run([
                    "docker", "run", "--rm", "--pull", "never", "--network", "container:" + name,
                    "--shm-size", "256m", "--user", "0:0", "-v", f"{ROOT}:/project:ro", "-v", f"{work}:/work",
                    *browser_args, browser_image, "node", "/project/tests/fixtures/update-browser.cjs", args.mode,
                 ], capture_output=True, text=True, timeout=170 if args.mode == "online" else 110)
                (work / "browser-done").write_text(str(browser_run.returncode))
                stdout, stderr = server.communicate(timeout=30)
                process = subprocess.CompletedProcess(argv, server.returncode or browser_run.returncode,
                                                       stdout + browser_run.stdout, stderr + browser_run.stderr)
            finally:
                if server.poll() is None:
                    subprocess.run(["docker", "stop", "-t", "2", name], capture_output=True, timeout=10)
                    server.communicate(timeout=10)
        else:
            process = subprocess.run(argv, capture_output=True, text=True, timeout=90)
        log = args.output.with_suffix(".log")
        log.write_text(process.stdout + process.stderr)
        if process.returncode:
            print(log.read_text(), file=sys.stderr)
            raise SystemExit(process.returncode)
        result = json.loads((work / "target-result.json").read_text())
        result.update(mode=args.mode, container=IMAGE, network="none", physical_pi=False,
                      rootfs_sha256=hashlib.sha256((stock / "rootfs-pCP64-16.1.gz").read_bytes()).hexdigest(),
                      openssl_tcz_sha256=hashlib.sha256((stock / "openssl.tcz").read_bytes()).hexdigest())
        if browser:
            result["browser_container"] = browser_image
            if args.browser_shell:
                result["browser_shell_sha256"] = hashlib.sha256(shell.read_bytes()).hexdigest()
                result["node_sha256"] = hashlib.sha256(node.read_bytes()).hexdigest()
            result["browser_driver_sha256"] = BROWSER_PACKAGE_SHA256
            result["payload_sha256"] = {label: {role: hashlib.sha256((work / label / (role + ".tcz")).read_bytes()).hexdigest()
                                                  for role in ("runtime", "web")} for label in ("ABC" if "c" in fixtures else "AB")}
            if args.mode == "online":
                result["original_bootstrap_sha256"] = hashlib.sha256((work / "previous-bootstrap.gz").read_bytes()).hexdigest()
            screenshots = args.output.with_suffix("")
            screenshots.mkdir(exist_ok=True)
            for path in work.glob("*.png"):
                shutil.copyfile(path, screenshots / path.name)
            if (work / "pairing-result.json").exists():
                result["pairing"] = json.loads((work / "pairing-result.json").read_text())
        args.output.write_text(json.dumps(result, indent=2) + "\n")
        print(args.output.read_text())


if __name__ == "__main__":
    main()
