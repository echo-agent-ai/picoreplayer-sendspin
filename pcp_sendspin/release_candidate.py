"""Prepare keyless, isolated build inputs from stable Sendspin CLI releases."""

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import bootstrap, build, cpp_builder, update_bundle


ROOT = build.PROJECT_ROOT
BASE_PROFILE = "pcp-11.1.0-sendspin-cpp-cli-web-updates.3"
APP = "echo-agent-ai/picoreplayer-sendspin"
CLI = "Sendspin/sendspin-cpp-cli"
SDK = "Sendspin/sendspin-cpp"
NUMBER = r"(0|[1-9][0-9]{0,8})"
TAG = re.compile(rf"v{NUMBER}\.{NUMBER}\.{NUMBER}")
RELEASE = re.compile(rf"cpp-cli-{TAG.pattern}-pcp\.{NUMBER}-web-updates\.{NUMBER}")
SHA = re.compile(r"[a-f0-9]{40}")
PRIOR = (1, 0, 1, 1, 2)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("unexpected redirect from the official metadata or source endpoint")


def fetch(url, limit):
    req = Request(url, headers={"User-Agent": "pcp-sendspin-release-candidate"})
    with build_opener(NoRedirect()).open(req, timeout=30) as response:
        body = response.read(limit + 1)
    if len(body) > limit:
        raise ValueError(f"official response too large: {url}")
    return body


def api(repo, endpoint):
    return json.loads(fetch(f"https://api.github.com/repos/{repo}/{endpoint}", 8 << 20))


def releases(repo):
    result = []
    for page in range(1, 11):
        rows = api(repo, f"releases?per_page=100&page={page}")
        if not isinstance(rows, list) or len(rows) > 100:
            raise ValueError("invalid GitHub releases metadata")
        result.extend(rows)
        if len(rows) < 100:
            return result
    raise ValueError(f"release listing exceeds pagination bound: {repo}")


def commit(repo, tag):
    if not TAG.fullmatch(tag):
        raise ValueError(f"expected stable tag, got {tag!r}")
    ref = api(repo, f"git/ref/tags/{tag}")
    if ref.get("ref") != "refs/tags/" + tag:
        raise ValueError(f"missing official tag: {repo} {tag}")
    obj = ref["object"]
    for _ in range(4):
        if not SHA.fullmatch(obj["sha"]):
            break
        if obj["type"] == "commit":
            return obj["sha"]
        if obj["type"] != "tag":
            break
        obj = api(repo, "git/tags/" + obj["sha"])["object"]
    raise ValueError(f"could not resolve immutable commit for {repo} {tag}")


def versions(rows, pattern):
    result = []
    for row in rows:
        if not all(type(row.get(field)) is bool for field in ("draft", "prerelease")):
            raise ValueError("missing release visibility metadata")
        if row["draft"] or row["prerelease"]:
            continue
        tag = row["tag_name"]
        if pattern is RELEASE and not tag.startswith("cpp-cli-"):
            continue  # Older Go release naming is unrelated.
        match = pattern.fullmatch(tag)
        if not match:
            raise ValueError(f"ambiguous stable release version: {tag!r}")
        result.append(tuple(map(int, match.groups())))
    return result


def choose_release(mode, upstream, application, revision):
    if (mode == "revision") != (revision is not None):
        raise ValueError("only revision mode requires --revision")
    if mode == "trial":
        return "cpp-cli-v1.0.1-pcp.1-web-updates.3"
    latest = max([PRIOR, *versions(application, RELEASE)])
    supported = versions(upstream, TAG)
    if not supported:
        raise ValueError("no official stable CLI release")
    if mode == "discover":
        version = max(supported)
        if version <= latest[:3]:
            return None
        pcp, web = 1, 1
    elif mode == "revision":
        version, pcp, web = latest[:3], latest[3], revision
        if version not in supported or pcp != 1:
            raise ValueError("latest appliance has no supported official CLI or patch revision")
        if not latest[4] < web <= 999999999:
            raise ValueError("explicit web revision must be newer than the existing appliance")
        if latest[:4] != PRIOR[:4]:
            raise ValueError("web-only revision requires trusted immutable CLI/SDK and player hashes "
                             "for the previous release; its version tag alone is insufficient")
    else:
        raise ValueError(f"unknown mode {mode!r}")
    return "cpp-cli-v{}.{}.{}-pcp.{}-web-updates.{}".format(*version, pcp, web)


def build_files(archive, tag=None):
    """Compare build contracts as data. Never configure a downloaded project on the host."""
    selected = {}
    sdk_tag = None
    total = 0
    with tarfile.open(archive, "r|gz") as source:
        for count, item in enumerate(source, 1):
            total += item.size
            if count > 10000 or total > 128 << 20:
                raise ValueError("upstream source exceeds inspection bounds")
            path = Path(item.name)
            if path.name not in ("CMakeLists.txt", ".gitmodules", "idf_component.yml") and path.suffix != ".cmake":
                continue
            rel = "/".join(path.parts[1:])
            if not item.isfile() or item.size > 2 << 20 or rel in selected:
                raise ValueError(f"invalid build input: {rel!r}")
            content = source.extractfile(item).read()
            if tag and rel == "CMakeLists.txt":
                text = content.decode()
                pattern = r'(set\(SENDSPIN_GIT_TAG ")([^"]+)(" CACHE STRING)'
                tags = re.findall(pattern, text)
                if len(tags) != 1 or not TAG.fullmatch(tags[0][1]):
                    raise ValueError("expected one stable SDK pin in CLI CMakeLists.txt")
                sdk_tag = tags[0][1]
                text = re.sub(pattern, r"\1<SDK>\3", text)
                text, n = re.subn(r"(project\(sendspin-cpp-cli\s+VERSION )" +
                                  re.escape(tag[1:]) + r"(?=\s)", r"\1<CLI>", text)
                if n != 1:
                    raise ValueError(f"CLI project version does not match {tag}")
                content = text.encode()
            selected[rel] = hashlib.sha256(content).hexdigest()
    if not selected or (tag and not sdk_tag):
        raise ValueError("missing upstream build contract or SDK pin")
    return selected, sdk_tag


def resolve_inputs(baseline, cli_tag, cache, resolve=commit, download=None):
    """Advance only the two supported source rows; all tool and library pins stay fixed."""
    lock = copy.deepcopy(baseline)
    sdk_tag = None
    for name, repo in (("cli", CLI), ("sdk", SDK)):
        row = next(r for r in lock["inputs"] if r["name"] == name)
        old_tag = baseline["upstream_release_label" if name == "cli" else "sdk_tag"]
        tag = cli_tag if name == "cli" else sdk_tag
        revision = resolve(repo, tag)
        if not SHA.fullmatch(revision):
            raise ValueError(f"missing immutable {name} revision")
        if tag == old_tag and revision != row["revision"]:
            raise ValueError(f"official {name} tag {tag} changed since it was pinned")

        def source_bytes(url):
            return download(url) if download else fetch(url, 32 << 20)

        old = cache / (row["sha256"] + ".tar.gz")
        if not old.exists():
            old.write_bytes(source_bytes(row["url"]))
        if cpp_builder.sha256(old) != row["sha256"]:
            raise ValueError(f"baseline {name} checksum mismatch")
        old_files, _ = build_files(old, old_tag if name == "cli" else None)
        url = f"https://codeload.github.com/{repo}/tar.gz/{revision}"
        if revision != row["revision"]:
            raw = source_bytes(url)
            digest = hashlib.sha256(raw).hexdigest()
            new = cache / (digest + ".tar.gz")
            new.write_bytes(raw)
        else:
            new, digest = old, row["sha256"]
        new_files, dependency = build_files(new, tag if name == "cli" else None)
        if new_files != old_files:
            changed = sorted(k for k in old_files.keys() | new_files.keys() if old_files.get(k) != new_files.get(k))
            raise ValueError(f"{name} dependency/build contract changed; inspect {', '.join(changed)} and port pins")
        if name == "cli":
            sdk_tag = dependency
        lock[name + "_revision"] = revision
        row.update(revision=revision, url=url, sha256=digest)
    lock.update(upstream_release_label=cli_tag, sdk_tag=sdk_tag, appliance_version=cli_tag + "-pcp.1")
    return lock


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def replace_once(path, old, new):
    data = path.read_text()
    if data.count(old) != 1:
        raise ValueError(f"expected one {old!r} in {path.name}; inspect before updating")
    path.write_text(data.replace(old, new))


def copy_source(profile, dest):
    allowed = {"bootstrap": bootstrap.FIXED_FILES, "runtime": update_bundle.OWNED_FILES["runtime"],
               "www": update_bundle.OWNED_FILES["web"]}
    for path in build.rebuild_source_paths(profile):
        relative = path.relative_to(ROOT)
        target = dest / relative
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            if relative.parts[0] == "overlay" and "/".join(relative.parts[2:]) not in allowed[relative.parts[1]]:
                raise ValueError(f"unowned overlay source: {relative}")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)


def derive_player(source, lock, work, cache):
    patch = next(row for row in lock["patches"] if row["source"] == "cli")
    path = source / patch["path"]
    replace_once(path, '-pcp.1+ee76f35f"', f'-pcp.1+{lock["cli_revision"][:8]}"')
    patch["sha256"] = cpp_builder.sha256(path)
    write_json(source / "pcp_sendspin/cpp_inputs.json", lock)
    output = work / "player"
    try:
        subprocess.run([sys.executable, "-B", str(source / "pcp_sendspin/cpp_builder.py"),
                        lock["appliance_version"], str(output)], cwd=source, check=True,
                       env={**os.environ, "PCP_CPP_CACHE": str(cache)})
    except subprocess.CalledProcessError as error:
        # The caller discards the scratch tree. Carry a bounded tail out as a
        # single printable line, never as terminal escapes or workflow commands.
        for log in (output / "compile.log", output / "configure.log"):
            if log.is_file():
                with log.open("rb") as stream:
                    stream.seek(max(0, log.stat().st_size - 2048))
                    tail = repr(stream.read(2048)).replace("::", r"\x3a\x3a").replace("##[", r"\x23\x23[")
                raise RuntimeError(f"player builder exited {error.returncode}; {log.name} tail: {tail}") from error
        raise
    elf = (output / "elf.txt").read_text()
    if set(re.findall(r"\(NEEDED\).*?\[(.*?)\]", elf)) != {
            "libasound.so.2", "libdns_sd.so.1", "libm.so.6", "libc.so.6"}:
        raise ValueError("new ELF dependency set requires appliance compatibility review")
    binary = output / cpp_builder.BINARY
    archive = output / f"{binary.name}-{lock['appliance_version']}.tar.gz"
    return cpp_builder.sha256(binary), cpp_builder.sha256(archive)


def install_profile(source, profile, name, release, lock, binary, archive):
    patches = {r["source"]: r for r in lock["patches"]}
    fields = dict(name=name, artifact_version=release, sendspin_version=lock["appliance_version"],
                  sendspin_cli_revision=lock["cli_revision"], sendspin_library_revision=lock["sdk_revision"],
                  sendspin_binary_sha256=binary, sendspin_sha256=archive,
                  sendspin_cli_patch_sha256=patches["cli"]["sha256"], sendspin_patch_sha256=patches["sdk"]["sha256"],
                  additional_source_hashes=tuple((p, cpp_builder.sha256(source / p))
                                                 for p, _ in profile.additional_source_hashes))
    # Emit literal data only, before parser initialization. Archived historical profiles retain their pins.
    code = source / "pcp_sendspin/build.py"
    declaration = (f"RELEASES[{name!r}] = replace(RELEASES[{profile.name!r}], **{fields!r})\n"
                   f"RELEASES[{profile.name!r}] = replace(RELEASES[{profile.name!r}], "
                   f"buildable_with_current_overlays=False, superseded_by={name!r})\n\n")
    replace_once(code, "def build_parser()", declaration + "def build_parser()")
    replace_once(code, "default=_ONLINE_UPDATES_PROFILE,", f"default={name!r},")
    replace_once(source / profile.image_builder_path, f'PROFILE="{profile.name}"', f'PROFILE="{name}"')


def check_profile(source, name, release, player=None):
    # Import the actual emitted builder in a fresh interpreter, not this module's baseline.
    script = """
import sys
from pathlib import Path
from pcp_sendspin import build
p = build.RELEASES[build.build_parser().parse_args([]).profile]
build.verify_release_patch_provenance(p)
if (p.name, p.artifact_version) != tuple(sys.argv[1:3]) or not p.buildable_with_current_overlays:
    raise ValueError("isolated profile or release mismatch")
if len(sys.argv) == 4:
    root = Path(sys.argv[3])
    build.verify_sha256(root / p.sendspin_binary_name, p.sendspin_binary_sha256, "derived executable")
    archive = root / f"{p.sendspin_binary_name}-{p.sendspin_version}.tar.gz"
    build.verify_sha256(archive, p.sendspin_sha256, "derived archive")
"""
    args = [sys.executable, "-B", "-c", script, name, release]
    if player is not None:
        args.append(str(player))
    subprocess.run(args, cwd=source, check=True)


def prepare(mode, output, revision=None):
    if not output.is_absolute() or (output.exists() and (not output.is_dir() or any(output.iterdir()))):
        raise ValueError("--output must be a fresh or empty absolute directory")
    output = output.resolve()
    if output.is_relative_to(ROOT) and not output.is_relative_to(ROOT / "build"):
        raise ValueError("inside the checkout, place the isolated workspace under build/")
    output.mkdir(parents=True, exist_ok=True)
    release = choose_release(mode, releases(CLI) if mode != "trial" else [],
                             releases(APP) if mode != "trial" else [], revision)
    record = dict(mode=mode, release=release)
    if release is not None:
        profile = build.RELEASES[BASE_PROFILE]
        build.verify_release_patch_provenance(profile)
        baseline = cpp_builder.load_inputs()
        stable = release.split("-")[2]
        dynamic = stable != baseline["upstream_release_label"]
        name = BASE_PROFILE if release == profile.artifact_version else "pcp-11.1.0-sendspin-" + release
        with tempfile.TemporaryDirectory(prefix=".prepare-", dir=output) as tmp:
            work = Path(tmp)
            source = work / "source"
            copy_source(profile, source)
            lock = baseline
            binary, archive = profile.sendspin_binary_sha256, profile.sendspin_sha256
            if dynamic:
                cache = work / "inputs"
                cache.mkdir()
                lock = resolve_inputs(baseline, stable, cache)
                binary, archive = derive_player(source, lock, work, cache)
            elif mode != "trial":
                for repo, tag, digest in [(CLI, stable, lock["cli_revision"]),
                                          (SDK, lock["sdk_tag"], lock["sdk_revision"])]:
                    if commit(repo, tag) != digest:
                        raise ValueError(f"{repo} tag {tag} no longer matches pinned source")
            if name != BASE_PROFILE:
                install_profile(source, profile, name, release, lock, binary, archive)
            check_profile(source, name, release, work / "player" if dynamic else None)
            git_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
            record.update(profile=name, source_commit=git_commit, player_version=lock["appliance_version"],
                          cli_revision=lock["cli_revision"], sdk_revision=lock["sdk_revision"],
                          inputs=lock["inputs"], patches=lock["patches"], sdk_tag=lock["sdk_tag"],
                          dependency_changes={key: {"from": baseline[key], "to": lock[key]} for key in
                                              ("cli_revision", "sdk_revision") if baseline[key] != lock[key]},
                          input_lock_sha256=cpp_builder.sha256(source / "pcp_sendspin/cpp_inputs.json"),
                          binary_sha256=binary, archive_sha256=archive, requires_state_roundtrip=dynamic,
                          compatibility=bootstrap.compatibility_record(profile, lock))
            source.rename(output / "source")
    write_json(output / "candidate.json", record)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True, choices=["trial", "discover", "revision"])
    parser.add_argument("--revision", type=int)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    record = prepare(args.mode, args.output, args.revision)
    print(record["release"] or "No newer upstream CLI release")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, RuntimeError, subprocess.SubprocessError, tarfile.TarError) as error:
        sys.exit(f"candidate preparation failed: {error}")
