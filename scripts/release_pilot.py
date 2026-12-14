"""Loopback-only playback and fixed-updater trial using the inspected image."""
import os
from pathlib import Path
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pcp_sendspin import release_candidate as discovery
from scripts import release as r
from scripts.release_build import IMAGE, run


# Wheels from the existing Python 3.12 ARM64 independent reference-server fixture.
# Used only in the secret-free playback job; never installed on the runner host.
WHEELS = """
aiohappyeyeballs==2.7.1 9243213661e29250eb41368e5daa826fc017156c3b8a11440826b2e3ed376472
aiohttp==3.14.5 abfda5cb094a829f7bc25216a32f7db2e85cc65bd59910f8e7b40b3d9b224764
aiosendspin==10.0.0 ed17f8b91ff1389e805eee7eddcfa1724a9fe654e93e3bc2aabdcc4544955f03
aiosignal==1.4.0 053243f8b92b990551949e63930a839ff0cf0b0ebbe0597b0f3fb19e1a0fe82e
attrs==26.1.0 c647aa4a12dfbad9333ca4e71fe62ddc36f4e63b2d260a37a8b83d2f043ac309
av==19.1.0 b12898d1d6179ebd544e9b10b857396f9656cb654c3c2ae0056772c06c10ddf0
cffi==2.1.1 68e62fe11f30d5ca8289242866f0a5291402d8529ca2178ab8afc5c9694ae890
cpace==0.1.0 9fabb60a711a85934225be4081b3f5994e1ca4cd1335c5b9171770c8f1a2fda3
cryptography==51.0.1 5aab91224c3816f77309554a2ffa0d00df12c335fee028e17d448678a2bd71c3
frozenlist==1.8.0 96f423a119f4777a4a056b66ce11527366a8bb92f54e541ade21f2374433f6d4
idna==3.22 31a31af1332d71003834bba75d6ace36b5c68932a27e803d745d3fb0e78988e4
ifaddr==0.2.0 085e0305cfe6f16ab12d72e2024030f5d52674afad6911bb1eee207177b8a748
mashumaro==3.23 a671279ce93119d41c54adcd767753ae68adb32b9473de2f9d5d1720d2376231
multidict==7.2.1 fa0ecd064b0ae18d235283abb5adbc4e07304dba8f2aa7c0d61f28bebcc70d4c
noiseprotocol==0.3.1 2e1a603a38439636cf0ffd8b3e8b12cee27d368a28b41be7dbe568b2abb23111
numpy==2.5.5 a0750f2156d53446caca85663d0b65d67214e1664b9050454a731ea1418d176a
orjson==3.13.0 ae1d895cf7bbfd50ef34bb63bb727b14514f259f3e3f8dd010783bd38e864c6e
pillow==13.0.0 8bf295fe459343bc6093c8e5e0df60bfa189e0fcb775a22e2c2488fdeccc6c0d
propcache==0.5.4 60a64cbccaa11b7760ce705a14ada17ba459e7ca9f23ba587eb013821032d7ef
pycparser==3.12 a076f3f489b39b43ed13563a1dafe42447445bec2e294154ec5c57fcdda4c85e
typing_extensions==4.16.0 481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8
yarl==1.25.1 4d781294bb815ecb5ea57ff6bbf8038e0a31a95fdf3e1788f66e0dc100d64b58
zeroconf==0.154.1 c294a388015f8a36af2b01577aadb25d9be3a817cf48a45f6f32cee742a290a4
"""


def fixture(work):
    if "PCP_REFERENCE_SITE" in os.environ:  # locally retained test dependencies
        site = Path(os.environ["PCP_REFERENCE_SITE"]).resolve(strict=True)
        r.require((site / "aiosendspin-10.0.0.dist-info").is_dir(), "Expected existing reference fixture")
        return site
    lock = work / "reference.txt"
    lock.write_text("".join(f"{package} --hash=sha256:{sha}\n"
                            for package, sha in (line.split() for line in WHEELS.strip().splitlines())))
    site = work / "reference"
    site.mkdir()
    run("docker", "run", "--rm", "--pull", "never", "--user", f"{os.getuid()}:{os.getgid()}",
        "-v", f"{lock}:/lock:ro", "-v", f"{site}:/site", IMAGE, "python3", "-m", "pip", "--isolated",
        "install", "--no-cache-dir", "--disable-pip-version-check", "--no-compile", "--no-deps",
        "--target", "/site", "--only-binary=:all:", "--require-hashes", "-r", "/lock")
    return site


def previous_bundle(work, tag):
    """Fetch only the greatest published stable predecessor from the fixed repository."""
    app = discovery.releases(discovery.APP)
    previous = max(discovery.versions(app, discovery.RELEASE), default=None)
    r.require(previous is not None, "State format proof needs a previously published production-signed bundle")
    old_tag = "cpp-cli-v{}.{}.{}-pcp.{}-web-updates.{}".format(*previous)
    r.require(previous < tuple(map(int, discovery.RELEASE.fullmatch(tag).groups())), "Candidate is not newer")
    old = work / r.asset_names(old_tag)[0]
    url = f"https://github.com/{discovery.APP}/releases/download/{old_tag}/{r.asset_names(old_tag)[0]}"
    with urlopen(url, timeout=60) as stream:
        old.write_bytes(stream.read(r.wire.MAX_BUNDLE + 1))
    verified = r.verify_update_bundle(old, r.PUBLIC, r.COMPAT)
    r.require(verified["manifest"]["release"] == old_tag, "Wrong previous signed release")
    return old


def check(work, artifacts, inspected, release_dir, data):
    boot = work / "boot.json"
    run(sys.executable, "-B", ROOT / "scripts/verify-web-updates.py", "--mode", "bootstrap",
        "--artifacts-root", artifacts, "--work-dir", work / "boot", "--output", boot, "--payload-root", inspected)
    booted = r.read_json(boot)
    inspection = r.read_json(inspected / "inspection.json")
    generation = booted["candidate_generation"]
    r.require(r.wire.is_digest(generation) and generation == inspection["factory_generation"],
              "Bootstrap did not select the inspected candidate")
    stock = artifacts / "cpp-player/stock-inspection"
    packages = artifacts / "cpp-player/runtime-packages-16"
    libs = ["/pcp/lib", "/pcp/usr/lib", "/alsa/usr/local/lib"] + [
        "/packages/" + p.name + "/usr/local/lib" for p in sorted(packages.iterdir())]
    pilot = work / "playback"
    pilot.mkdir()
    transition = data["requires_state_roundtrip"]
    site = fixture(work)
    roundtrip = None
    if transition:
        old = previous_bundle(work, data["release"])
        run(sys.executable, "-B", ROOT / "scripts/verify-release-pairing.py", "--previous-bundle", old,
            "--release-dir", release_dir, "--artifacts-root", artifacts, "--work-dir", work / "roundtrip",
            env={**os.environ, "PCP_REFERENCE_SITE": str(site)})
        receipt = work / "roundtrip/pairing.json"
        paired = r.read_json(receipt)
        r.require(paired["candidate"]["release"] == data["release"] and
                  paired["candidate"]["player_sha256"] == data["binary_sha256"] and
                  paired["pairing_attempts"] == 1, "Roundtrip is not the candidate under review")
        roundtrip = {"previous_release": paired["previous"]["release"], "previous_bundle_sha256": r.digest(old),
                     "candidate_generation": paired["candidate"]["generation"], "receipt_sha256": r.digest(receipt)}
    argv = ["docker", "run", "--rm", "--pull", "never", "--network", "none", "--cap-add", "SYS_PTRACE",
            "-e", "LD_LIBRARY_PATH=" + ":".join(libs), "-e", "PYTHONPATH=/reference",
            "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", f"HOST_OWNER={os.getuid()}:{os.getgid()}",
            "-v", f"{pilot}:/pilot", "-w", "/pilot"]
    for path, target in [(site, "/reference"), (stock / "rootfs", "/pcp"), (stock / "libasound", "/alsa"),
                         (stock / "rootfs/lib/ld-linux-aarch64.so.1", "/lib/ld-linux-aarch64.so.1"),
                         (packages, "/packages"), (inspected / "runtime", "/runtime"), (inspected / "www", "/www"),
                         (ROOT / "tests/test_cpp_player.py", "/project/tests/test_cpp_player.py"),
                         (ROOT / "scripts/verify-cpp-player.py", "/project/scripts/verify-cpp-player.py")]:
        argv += ["-v", f"{path}:{target}:ro"]
    run(*argv, IMAGE, "sh", "-eu", "-c", """
trap 'chown -R "$HOST_OWNER" /pilot' EXIT
useradd -g staff -M tc
for p in /packages/* /alsa /runtime /www; do cp -a "$p"/. /; done
mkdir -p /tmp/tcloop /tmp/pcp-tools /work
ln -s /packages/avahi /tmp/tcloop/avahi
for a in start-stop-daemon timeout httpd; do ln -s /pcp/bin/busybox "/tmp/pcp-tools/$a"; done
ln -sf /pcp/bin/busybox /bin/sh
/bin/sh /usr/local/tce.installed/avahi
/bin/sh /usr/local/tce.installed/dbus
export LD_LIBRARY_PATH="/usr/local/lib:$LD_LIBRARY_PATH"
/pcp/bin/busybox syslogd -O /tmp/avahi-syslog
export CPP_PLAYER=/usr/local/bin/sendspin-cli
python3 -B -m unittest discover -s /project/tests -p test_cpp_player.py
python3 -B /project/scripts/verify-cpp-player.py --player "$CPP_PLAYER" --mode interop --output /pilot/interop.json
""")
    result = r.read_json(pilot / "interop.json")
    return {"image_bundle_equality": inspection["image_bundle_payload_equality"], "boot_generation": generation,
            "boot_rollback": booted["upgrade_rollback"] == "A -> B -> A" and booted["player_data_preserved"],
            "paired_pcm": result["strict_encrypted_token_pairing"] and result["fresh_zero_pcm"]["peak"] == 0
                          and result["accepted_23_pcm"]["peak"] == 452,
            "persistence": result["restored_23_first_pcm"]["peak"] == 452 and result["restored_muted_first_pcm"]["peak"] == 0,
            "player_sha256": result["player_sha256"], "old_new_old": transition,
            "roundtrip": roundtrip,
            "trial_image_sha256": inspection["image_sha256"]}
