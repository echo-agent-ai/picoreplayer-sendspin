"""Loopback-only GitHub release peer for the disposable appliance network namespace."""

import ssl
import subprocess
from pathlib import Path


async def start_release_peer(app, root, release):
    from aiohttp import web

    api, github, assets = "api.github.com", "github.com", "release-assets.githubusercontent.com"
    hosts = [api, github, assets]
    with open("/etc/hosts", "a") as out:
        out.write("\n127.0.0.1 " + " ".join(hosts) + "\n")
    cert, key = root / "peer.pem", root / "peer-key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=Isolated pilot", "-addext", "subjectAltName=" + ",".join("DNS:" + h for h in hosts),
                    "-keyout", key, "-out", cert], check=True, capture_output=True)
    ca = Path("/usr/local/etc/ssl/certs/ca-certificates.crt")
    ca.parent.mkdir(parents=True, exist_ok=True)
    ca.write_bytes(cert.read_bytes())
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    key.unlink()
    peer = web.Application()
    traffic = []
    mode = "valid"
    body = (root / "C/update.pcpsu").read_bytes()
    name = f"piCorePlayer11.1.0-sendspin-{release}-arm64.pcpsu"
    repo = "echo-agent-ai/picoreplayer-sendspin"
    download = f"/{repo}/releases/download/{release}/{name}"
    asset_path = "/test/bundle"

    async def serve(request):
        traffic.append({"host": request.host, "path": str(request.rel_url), "mode": mode})
        if request.host == api and request.path == f"/repos/{repo}/releases":
            if request.query != {"per_page": "5", "page": "1"}:
                raise web.HTTPNotFound()
            return web.json_response([{"tag_name": release, "draft": False, "prerelease": False,
                                       "assets": [{"state": "uploaded", "size": len(body), "name": name,
                                                   "browser_download_url": "https://" + github + download}]}])
        if request.host == github and request.path == download:
            raise web.HTTPFound(location="https://" + assets + asset_path)
        if request.host != assets or request.path != asset_path:
            raise web.HTTPNotFound()
        if mode == "interrupted":
            response = web.StreamResponse(headers={"Content-Length": str(len(body))})
            await response.prepare(request)
            await response.write(body[:len(body) // 2])
            request.transport.close()
            return response
        # A complete response with one changed byte must fail payload verification.
        return web.Response(body=body if mode == "valid" else body[:-1] + bytes([body[-1] ^ 1]))

    async def set_mode(request):
        nonlocal mode
        mode = request.match_info["mode"]
        return web.json_response({"mode": mode})

    async def requests_seen(request):
        return web.json_response(traffic)

    app.router.add_post("/asset/{mode:valid|damaged|interrupted}", set_mode)
    app.router.add_get("/traffic", requests_seen)
    peer.router.add_get("/{path:.*}", serve)
    runner = web.AppRunner(peer)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 443, ssl_context=context).start()
    return runner
