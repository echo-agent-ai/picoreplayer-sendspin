"""Secret-free ARM64 stages. Not imported by the signing or publishing commands."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

from pcp_sendspin import build
from pcp_sendspin.source_bundle import extract_rebuild_source_bundle
from scripts import release as r


IMAGE = "python@sha256:b4932937ea279bd16ddec18a0032569086dc5572512097c9670f559729be8b0c"
STOCK = build.RELEASES["pcp-11.1.0-sendspin-cpp-cli-web-updates.2"]


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def source_archive(source, profile, destination):
    run(sys.executable, "-B", "-c",
        "from pathlib import Path; import sys; from pcp_sendspin.build import RELEASES, write_rebuild_source_bundle;"
        "write_rebuild_source_bundle(RELEASES[sys.argv[1]], Path(sys.argv[2]))", profile, destination, cwd=source)


def image(source, archive, player, cache, out, mode, credential):
    stock = build.obtain_artifact(None, STOCK.image_url, STOCK.image_sha256, cache, "stock image", "--image")
    run("sh", source / "scripts/build-image-clean-room-web-updates.sh", archive, r.digest(archive),
        stock, player, out, mode, credential, env={**os.environ, "PCP_CPP_RUNTIME_CACHE": str(cache),
        "PCP_SQUASHFS_DEB": str(cache / "image-toolchain/squashfs-tools_4.5.1-1_arm64.deb")})
    run("sha256sum", "--check", "SHA256SUMS", cwd=out)


def inspect(source, cache, release_dir, work, test):
    # The independent inspector compares against its own checkout. Install only
    # its two trusted drivers in the extracted profile; neither belongs in the rebuild archive.
    for path in ("scripts/prepare-release-runtime.py", "tests/fixtures/inspect_update_image.py"):
        (source / path).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(r.ROOT / path, source / path)
    artifacts = work / "artifacts"
    artifacts.mkdir(parents=True)
    (artifacts / "cache").symlink_to(cache, target_is_directory=True)
    inspection = work / "inspection"
    run(sys.executable, "-B", source / "scripts/prepare-release-runtime.py", "--artifacts-root", artifacts,
        "--release-dir", release_dir, "--work-dir", inspection, *(["--test-trust"] if test else []))
    return artifacts, inspection


def finish(directory, checksum, commit, tag, sig, public, cache, work, output, test=False):
    r.verify_candidate(directory, checksum, commit, tag)
    r.check_binding(directory, checksum, sig, public)
    extract_rebuild_source_bundle(directory / "source.tar.gz", work / "sources")
    source = work / "sources/picoreplayer-sendspin"
    r.require((source / "config/update-public-key.pem").read_bytes() == public.read_bytes(), "Unexpected source key")
    out = work / "final/image"
    image(source, directory / "source.tar.gz", directory / "player.tar.gz", cache, out, "--signature",
          sig / "manifest.sig")
    _, inspected = inspect(source, cache, out, work / "independent", test)
    return r.stage_assets(directory, checksum, commit, tag, out, public, output, r.read_json(inspected / "inspection.json"))


def assemble(args):
    work = args.work.resolve()
    work.mkdir(parents=True)
    checksum = finish(args.candidate.resolve(), args.digest, args.commit, args.release, args.signature_dir.resolve(),
                      args.public_key.resolve(), args.cache.resolve(), work, args.output.resolve())
    job_output("assets_digest", checksum)


def job_output(key, value):
    if "GITHUB_OUTPUT" in os.environ:
        r.require("\n" not in value and "\r" not in value, "Invalid workflow output")
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            print(f"{key}={value}", file=out)
    print(f"{key}={value}")


def seal(directory, evidence, commit, tag):
    files = {name: r.digest(directory / name) for name in r.LIMITS}
    r.write_json(directory / "review.json", {"schema": 1, "files": files, "evidence": evidence})
    checksum = r.digest(directory / "review.json")
    r.verify_candidate(directory, checksum, commit, tag)
    return checksum


def prepare(args):
    from scripts import release_pilot

    discovery = args.discovery.resolve()
    data = r.read_json(discovery / "candidate.json")
    tag = data["release"]
    if tag is None:
        print("No newer CLI release; no candidate, signature or draft.")
        return
    r.require(r.TAG.fullmatch(tag) and data["source_commit"] == args.commit, "Unexpected discovery identity")
    source, work, output, cache = discovery / "source", args.work.resolve(), args.output.resolve(), args.cache.resolve()
    work.mkdir(parents=True)
    output.mkdir(parents=True)
    public = source / "config/update-public-key.pem"
    r.require(public.read_bytes() == r.PUBLIC.read_bytes(), "Discovery changed installed production trust")
    r.require(r.digest(source / "pcp_sendspin/cpp_inputs.json") == data["input_lock_sha256"], "Input lock changed")
    shutil.copyfile(discovery / "candidate.json", output / "candidate.json")
    player = args.player
    if not player:
        run("sh", source / "scripts/build-sendspin-player-cpp.sh", data["player_version"], work / "player",
            env={**os.environ, "PCP_CPP_CACHE": str(cache / "cpp-pinned")})
        player = work / "player" / ("sendspin-cli-linux-arm64-" + data["player_version"] + ".tar.gz")
    r.require(r.digest(player) == data["archive_sha256"], "Candidate player archive mismatch")
    shutil.copyfile(player, output / "player.tar.gz")
    source_archive(source, data["profile"], output / "source.tar.gz")
    extract_rebuild_source_bundle(output / "source.tar.gz", work / "disposable")
    trial = work / "disposable/picoreplayer-sendspin"
    trial_public = trial / "config/update-public-key.pem"
    with tempfile.TemporaryDirectory(dir=work, prefix="trial-key-") as temp:
        private = Path(temp) / "key"
        run("openssl", "genpkey", "-algorithm", "Ed25519", "-out", private)
        run("openssl", "pkey", "-in", private, "-pubout", "-out", trial_public)
        trial_archive = work / "trial-source.tar.gz"
        source_archive(trial, data["profile"], trial_archive)
        seed = work / "seed/image"
        image(trial, trial_archive, output / "player.tar.gz", cache, seed, "--signing-key", private)
        artifacts, inspected = inspect(trial, cache, seed, work / "seed-check", test=True)
        bundle = seed / r.asset_names(tag)[0]
        with bundle.open("rb") as stream:
            raw, _, _ = r.wire.read_prefix(stream, bundle.stat().st_size)
        (output / "manifest.txt").write_bytes(raw)
        for role in ("runtime", "web"):
            shutil.copyfile(inspected / (role + ".tcz"), output / (role + ".tcz"))
        evidence = release_pilot.check(work, artifacts, inspected, seed, data)
        checksum = seal(output, evidence, args.commit, tag)
        if data["mode"] == "trial":
            # Rehearse the *same* signing/assembly/public-asset path against
            # separate test trust. Never upload this source, signature or release.
            pretend = work / "trial-candidate"
            shutil.copytree(output, pretend)
            shutil.copyfile(trial_archive, pretend / "source.tar.gz")
            test_sum = seal(pretend, evidence, args.commit, tag)
            sig = work / "trial-signature"
            r.sign(pretend, test_sum, args.commit, tag, private.read_bytes(), trial_public, sig)
            final = work / "trial-detached"
            final.mkdir()
            test_assets = final / "assets"
            asset_sum = finish(pretend, test_sum, args.commit, tag, sig, trial_public, cache, final, test_assets, test=True)
            r.verify_publication(test_assets, tag, asset_sum, args.commit, pretend, test_sum, trial_public)
    job_output("release", tag)
    job_output("digest", checksum)
    if "GITHUB_STEP_SUMMARY" in os.environ:
        import html
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
            print("### Candidate review\nRelease:", tag, "\n\nReview SHA-256:", checksum, file=summary)
            for name in ("candidate.json", "manifest.txt", "review.json"):
                print("\n" + name + "\n<pre>" + html.escape((output / name).read_text()) + "</pre>", file=summary)
