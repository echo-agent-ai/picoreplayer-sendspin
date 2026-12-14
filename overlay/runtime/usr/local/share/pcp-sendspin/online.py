"""Replaceable GitHub release discovery; ABI 1 alone verifies and selects TCZs."""

import json
import os
import sys

sys.path.insert(0, os.getenv("SENDSPIN_UPDATE_CODE_ROOT") or "/usr/local/share/pcp-sendspin-updater")
import platform_ops as fs
import update_format as wire
import web
from store import RESERVE, Store


REPOSITORY = "echo-agent-ai/picoreplayer-sendspin"
API = "https://api.github.com/repos/" + REPOSITORY + "/releases?per_page=5&page="
ASSETS = "https://github.com/" + REPOSITORY + "/releases/download/"
CDNS = ("release-assets.githubusercontent.com", "objects.githubusercontent.com")
CA = "/usr/local/etc/ssl/certs/ca-certificates.crt"
METADATA_LIMIT = 256 * 1024


def version(tag):
    if not isinstance(tag, str) or len(tag) > 96 or not tag.startswith("cpp-cli-v"):
        return None
    upstream = tag[9:].split("-pcp.")
    if len(upstream) != 2:
        return None
    cli, revisions = upstream[0].split("."), upstream[1].split("-web-updates.")
    if len(cli) != 3 or len(revisions) != 2:
        return None
    parts = cli + revisions
    if any(not n or len(n) > 9 or (len(n) > 1 and n.startswith("0"))
           or any(c not in "0123456789" for c in n) for n in parts):
        return None
    return tuple(int(n) for n in parts)


def choose_release(releases, running):
    base = version(running)
    if base is None:
        raise ValueError("Unknown running release; use Updates and recovery")
    seen = set()
    best = None
    for row in releases:
        if not isinstance(row, dict):
            raise ValueError("Invalid GitHub release metadata")
        if row.get("draft") is not False or row.get("prerelease") is not False:
            continue
        tag = row.get("tag_name")
        rank = version(tag)
        if rank is None or rank <= base:
            continue
        if tag in seen:
            raise ValueError("Ambiguous published release")
        seen.add(tag)
        name = "piCorePlayer11.1.0-sendspin-" + tag + "-arm64.pcpsu"
        url = ASSETS + tag + "/" + name
        assets = row.get("assets")
        if not isinstance(assets, list):
            raise ValueError("Missing published assets")
        matching = [a for a in assets if isinstance(a, dict) and a.get("name") == name]
        if len(matching) != 1:
            raise ValueError("Missing or ambiguous signed bundle")
        asset = matching[0]
        size = asset.get("size")
        if (asset.get("state") != "uploaded" or asset.get("browser_download_url") != url
                or type(size) is not int or not 77 <= size <= wire.MAX_BUNDLE):
            raise ValueError("Invalid published signed bundle")
        if best is None or rank > best["version"]:
            best = {"release": tag, "version": rank, "url": url, "size": size}
    return best


def cdn_url(url):
    if (len(url) > 8192 or not url.startswith("https://")
            or any(not 33 <= ord(c) <= 126 or c in "\\#" for c in url)):
        return False
    parts = url[8:].split("/", 1)
    return len(parts) == 2 and parts[0] in CDNS


def fetch(url, directory, maximum, asset=False):
    """One curl request per approved hop; never let curl follow a Location."""
    body = directory + "/body"
    info = directory + "/result"
    for hop in range(4 if asset else 1):
        # curl 8.0.1 cannot enforce --max-filesize on chunked transfers.
        # pCP ash's file limit uses 512-byte blocks, even without Content-Length.
        args = ["/usr/local/bin/curl", "--disable", "--silent", "--globoff", "--proxy", "",
                "--proto", "=https", "--cacert", CA, "--connect-timeout", "6",
                "--max-time", "45" if asset else "10", "--max-filesize", str(maximum),
                "--output", body, "--write-out", "%{http_code} %{redirect_url}", "--", url]
        cmd = " ".join(fs.quote(arg) for arg in args)
        blocks = (max(maximum, 8192) + 511) // 512
        if os.system("(umask 077; ulimit -f " + str(blocks) + " && exec " + cmd
                     + " >" + fs.quote(info) + ") 2>/dev/null") != 0:
            raise ValueError("GitHub transfer failed or exceeded its limit; check the network and retry")
        result = fs.read_file(info, 8192).decode().split(" ", 1)
        if result[0] == "200":
            if os.stat(body)[6] > maximum:
                raise ValueError("Download exceeded the expected size")
            return body
        if result[0] in ("403", "429"):
            raise ValueError("GitHub denied or rate-limited the request; try later")
        if (not asset or result[0] not in ("301", "302", "303", "307", "308")
                or len(result) != 2 or not cdn_url(result[1])):
            raise ValueError("Unexpected GitHub response or redirect")
        url = result[1]
    raise ValueError("Too many GitHub asset redirects")


def release_rows(directory):
    for page in range(1, 5):
        path = fetch(API + str(page), directory, METADATA_LIMIT)
        rows = json.loads(fs.read_file(path, METADATA_LIMIT).decode())
        if not isinstance(rows, list) or len(rows) > 5:
            raise ValueError("Invalid GitHub release page")
        for row in rows:
            yield row
        if len(rows) < 5:
            break


def receive_release(updater, stream, length, advertised):
    # Check before Store.receive can publish even a candidate record. The
    # receiver re-reads the identical open file and authenticates its contents.
    _, _, fields = wire.read_prefix(stream, length)
    if fields["release"] != advertised:
        raise ValueError("Signed release differs from the advertised version")
    stream.seek(0)
    return updater.receive(stream, length)


def online_action(updater, action):
    stream = None
    try:
        with fs.Lock(updater.run):
            status = updater.inspect()
            running = web.release_name(status, "running")
            if action == "download" and (status["pending_reboot"] or status["reboot_requested"]):
                raise ValueError("Reboot or cancel the pending update first")
            directory = updater.root + "/online"
            fs.private_directory(directory)
            # Fixed private names bound crash leftovers to a single download.
            paths = [directory + "/body", directory + "/result"]
            for path in paths:
                if fs.safe_path(path, 0x8000, allow_missing=True):
                    os.remove(path)
            try:
                free = os.statvfs(directory)
                if free[4] * free[1] < RESERVE + METADATA_LIMIT + 8192:
                    raise ValueError("Not enough free space to check for updates")
                offer = choose_release(release_rows(directory), running)
                tag = offer["release"] if offer else None
                if action == "check":
                    return {"ok": True, "status": status, "release": tag}
                if offer is None:
                    raise ValueError("No newer published release is available")
                free = os.statvfs(directory)
                size = offer["size"]
                if free[4] * free[1] < 2 * size + RESERVE + 8192:
                    raise ValueError("Not enough free space for download and verification")
                path = fetch(offer["url"], directory, size, True)
                if os.stat(path)[6] != size:
                    raise ValueError("Incomplete download; check the connection and retry")
                stream = open(path, "rb")
            finally:
                for path in paths:
                    if fs.path_kind(path) == 0x8000:
                        os.remove(path)
        # The fixed receiver acquires the same lock, rechecks pending state
        # and space, and validates the now-unlinked file (no path-reopen race).
        generation = receive_release(updater, stream, size, tag)
        return {"ok": True, "status": updater.inspect(), "release": tag,
                "candidate": {"id": generation, "release": tag}}
    finally:
        if stream is not None:
            stream.close()


def main(args):
    try:
        method, content_type, length, origin, host, site = args
        updater = Store(os.getenv("SENDSPIN_UPDATE_STATE_ROOT") or "/etc/sysconfig/tcedir/sendspin",
                        os.getenv("SENDSPIN_UPDATE_RUN_ROOT") or "/var/run/pcp-sendspin-updater",
                        os.getenv("SENDSPIN_UPDATE_TRUST_ROOT") or "/usr/local/share/pcp-sendspin-updater")
        web.same_origin(origin, host, site)
        if method == "GET":
            web.response({"ok": True, "csrf_token": web.page_token(updater), "status": updater.inspect()})
            return
        if method != "POST":
            raise web.RequestError(405, "Use a protected POST")
        if content_type.split(";", 1)[0].strip().lower() != "application/x-www-form-urlencoded":
            raise ValueError("Unsupported request content type")
        length = wire.decimal(length, 256)
        fields = web.read_form(web.Body(sys.stdin.buffer, length), length)
        web.authenticate(updater, fields.get("csrf_token", ""))
        if set(fields) != {"action", "csrf_token"} or fields["action"] not in ("check", "download"):
            raise ValueError("Unexpected online update action or fields")
        web.response(online_action(updater, fields["action"]))
    except web.RequestError as error:
        web.response({"ok": False, "error": error.message}, error.status)
    except ValueError as error:
        web.response({"ok": False, "error": str(error)}, 400)
    except (OSError, MemoryError, RuntimeError):
        web.response({"ok": False, "error": "Online update unavailable; check storage and network, then retry"}, 503)


if __name__ == "__main__":
    main(sys.argv[1:])
