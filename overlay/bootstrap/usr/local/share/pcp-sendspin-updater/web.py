"""Standalone bounded CGI interface for the fixed updater component."""

import json
import os
import sys

import platform_ops as fs
import update_format as wire


URL = "/cgi-bin/sendspin-update.cgi"
TOKEN_BYTES = 48


class RequestError(ValueError):
    def __init__(self, status, message):
        self.status = status
        self.message = message


class Body:
    """CONTENT_LENGTH is the CGI request boundary, not EOF on an open pipe."""
    def __init__(self, source, length):
        self.source = source
        self.remaining = length

    def read(self, size):
        if self.remaining == 0:
            return b""
        data = self.source.read(min(size, self.remaining))
        if data:
            self.remaining -= len(data)
        return data


def valid_token(value):
    return isinstance(value, str) and len(value) == TOKEN_BYTES and all(c in wire.HEX_CHARS for c in value)


def read_token(updater):
    try:
        token = fs.read_file(updater.run + "/web-token", TOKEN_BYTES).decode()
    except (OSError, ValueError):
        raise RequestError(403, "Reload this page before sending an update request")
    if not valid_token(token):
        raise RequestError(403, "Reload this page before sending an update request")
    return token


def page_token(updater):
    path = updater.run + "/web-token"
    if fs.path_kind(path):
        return read_token(updater)
    with fs.Lock(updater.run):
        if not fs.path_kind(path):
            fs.write_file(path, wire.hex_digest(os.urandom(24)).encode())
        return read_token(updater)


def authenticate(updater, supplied):
    expected = read_token(updater)
    if not valid_token(supplied):
        raise RequestError(403, "Invalid request token; reload this page")
    difference = 0
    for left, right in zip(expected, supplied):
        difference |= ord(left) ^ ord(right)
    if difference:
        raise RequestError(403, "Invalid request token; reload this page")


def same_origin(origin, host, site):
    if site and site not in ("same-origin", "none"):
        raise RequestError(403, "Cross-origin update request rejected")
    if origin and (not host or origin not in ("http://" + host, "https://" + host)):
        raise RequestError(403, "Cross-origin update request rejected")


def decode_form_part(raw):
    output = bytearray()
    index = 0
    while index < len(raw):
        byte = raw[index]
        if byte == 37:
            if index + 2 >= len(raw):
                raise ValueError("Invalid form encoding")
            pair = raw[index + 1:index + 3].decode()
            if any(c not in "0123456789abcdefABCDEF" for c in pair):
                raise ValueError("Invalid form encoding")
            byte = int(pair, 16)
            index += 2
        elif byte == 43:
            byte = 32
        if not 32 <= byte < 127:
            raise ValueError("Invalid form text")
        output.append(byte)
        index += 1
    return bytes(output).decode()


def read_form(body, length):
    if length > 8192:
        raise ValueError("Request body is too large")
    fields = {}
    for pair in wire.read_exact(body, length).split(b"&"):
        pieces = pair.split(b"=", 1)
        if len(pieces) != 2:
            raise ValueError("Invalid form field")
        key, value = (decode_form_part(piece) for piece in pieces)
        if key not in ("action", "csrf_token", "generation") or key in fields:
            raise ValueError("Unknown or duplicate form field")
        fields[key] = value
    return fields


def response(content, status=200, html=False):
    reason = {200: "OK", 400: "Bad Request", 403: "Forbidden", 405: "Method Not Allowed", 409: "Conflict", 503: "Service Unavailable"}[status]
    print("Status: " + str(status) + " " + reason + "\r")
    print("Content-Type: " + ("text/html; charset=utf-8" if html else "application/json") + "\r")
    print("Cache-Control: no-store\r")
    print("X-Content-Type-Options: nosniff\r")
    print("Content-Security-Policy: default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'\r")
    print("\r")
    print(content if html else json.dumps(content))
    sys.stdout.flush()


def escape(value):
    return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;").replace("'", "&#39;")


def release_name(status, role):
    generation = status[role]
    return status["releases"].get(generation, {}).get("release", "None")


def render_page(updater):
    token = page_token(updater)
    status = updater.inspect()
    data = json.dumps(status).replace("<", "\\u003c")
    rows = "".join('<div><dt>' + label + '</dt><dd id="version-' + role + '">' + escape(release_name(status, role)) + '</dd></div>'
                   for role, label in (("running", "Running release"), ("selected", "Next boot"), ("previous", "Previous release")))
    return '''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sendspin Updates — piCorePlayer</title><link rel="stylesheet" href="/css/pcp-sendspin-update.css">
<script src="/js/pcp-sendspin-update.js" defer></script></head><body>
<header><a href="/cgi-bin/sendspin.cgi">piCorePlayer · Sendspin</a><span>Updates &amp; recovery</span></header>
<main><h1>Sendspin updates</h1><p>Verify a signed release, then select it for the next boot.</p>
<input type="hidden" name="csrf_token" value="''' + token + '''">
<section aria-labelledby="installed-title"><h2 id="installed-title">Installed releases</h2><dl class="versions">''' + rows + '''</dl>
<p id="pending-message" role="status"></p><p id="recovery-message"></p>
<div class="actions"><button type="button" data-action="reboot" hidden>Reboot now</button>
<button type="button" data-action="cancel-pending" hidden>Cancel pending update</button>
<button type="button" data-action="rollback" hidden>Roll back</button></div></section>
<section aria-labelledby="upload-title"><h2 id="upload-title">Upload an update</h2>
<form id="upload-form"><label for="update-file">Signed update bundle (.pcpsu)</label>
<input id="update-file" type="file" accept=".pcpsu,application/octet-stream" required>
<button id="upload-button" type="submit">Upload and verify</button></form>
<progress id="upload-progress" max="100" value="0" hidden aria-label="Upload progress"></progress>
<p id="message" role="status" aria-live="polite"></p>
<div id="candidate-panel" hidden><h3>Verified update</h3><p id="candidate-version"></p>
<p id="candidate-target"></p><button type="button" data-action="install">Install update</button></div></section>
<section aria-labelledby="recovery-title"><h2 id="recovery-title">Recovery</h2>
<p>Factory release: <strong id="factory-version">''' + escape(release_name(status, "factory")) + '''</strong></p>
<button type="button" data-action="recover-factory">Use factory release</button>
<p class="hint">Keep this recovery address: <a href="''' + URL + '''">''' + URL + '''</a></p>
<p class="hint">Settings, device identity and pairings are preserved across updates and rollback.</p></section>
<noscript><p>Enable JavaScript to upload and manage signed updates.</p></noscript>
<p><a href="''' + URL + '''">Refresh after reboot</a></p></main>
<script id="update-status" type="application/json">''' + data + '''</script></body></html>'''


def queue_reboot(updater):
    with fs.Lock(updater.run):
        updater._writable()
        if not updater.inspect()["pending_reboot"]:
            raise ValueError("Select an update or rollback before requesting reboot")
        command = os.getenv("SENDSPIN_UPDATE_REBOOT_COMMAND") or "/usr/bin/exitcheck.sh"
        fs.checked(fs.base_command("test", ["-x", command]))
        fs.write_file(updater.run + "/reboot-requested", b"queued\n")
        return command


def dispatch_reboot(command):
    # All descriptors are detached. Only the explicit, authenticated reboot
    # action reaches this command, after the successful HTTP response is flushed.
    fs.checked("(" + fs.base_command("sleep", ["2"]) + " && " + fs.quote(command)
               + " reboot) </dev/null >/dev/null 2>&1 &")


def handle(updater, arguments):
    reboot = None
    try:
        if len(arguments) != 6:
            raise ValueError("Invalid request metadata")
        method, content_type, length, origin, host, site = arguments
        if method == "GET":
            response(render_page(updater), html=True)
            return
        if method != "POST":
            raise RequestError(405, "Use a protected POST for update actions")
        same_origin(origin, host, site)
        length = wire.decimal(length, wire.MAX_BUNDLE + TOKEN_BYTES + 1)
        body = Body(sys.stdin.buffer, length)
        content_type = content_type.split(";", 1)[0].strip().lower()
        if content_type == "application/octet-stream":
            if length <= TOKEN_BYTES + 1:
                raise ValueError("Update body is incomplete")
            prefix = wire.read_exact(body, TOKEN_BYTES + 1)
            if prefix[-1:] != b"\n":
                raise ValueError("Invalid upload framing")
            authenticate(updater, prefix[:-1].decode())
            generation = updater.receive(body, length - TOKEN_BYTES - 1)
            status = updater.inspect()
            fields = status["releases"][generation]
            response({"ok": True, "status": status, "candidate": {
                "id": generation, "release": fields["release"], "pcp_version": fields["pcp_version"]},
                "message": "Update verified. Review the release before installing."})
            return
        if content_type != "application/x-www-form-urlencoded":
            raise ValueError("Unsupported request content type")
        fields = read_form(body, length)
        authenticate(updater, fields.get("csrf_token", ""))
        action = fields.get("action")
        if set(fields) != ({"action", "csrf_token", "generation"} if action == "install" else {"action", "csrf_token"}):
            raise ValueError("Unexpected action fields")
        if action == "install":
            updater.install(fields["generation"])
            message = "Update selected. Reboot when ready."
        elif action == "rollback":
            updater.rollback()
            message = "Rollback selected. Reboot when ready."
        elif action == "cancel-pending":
            updater.cancel_pending()
            message = "Pending update cancelled."
        elif action == "recover-factory":
            updater.recover_factory()
            message = "Factory release selected."
        elif action == "reboot":
            reboot = queue_reboot(updater)
            message = "Reboot requested. Refresh this page after the device restarts."
        else:
            raise ValueError("Unknown update action")
        response({"ok": True, "status": updater.inspect(), "message": message})
    except RequestError as error:
        response({"ok": False, "error": error.message}, error.status)
    except ValueError as error:
        response({"ok": False, "error": str(error)}, 400)
    except OSError:
        response({"ok": False, "error": "Storage operation failed; the running release was not replaced"}, 503)
    if reboot is not None:
        dispatch_reboot(reboot)
