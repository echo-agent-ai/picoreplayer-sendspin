"""Real pCP HTTP/service workflow in the pinned, network-isolated browser image."""

import asyncio
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys


async def main():
    if os.geteuid() != 0 or not Path("/.dockerenv").exists() or set(os.listdir("/sys/class/net")) != {"lo"}:
        raise RuntimeError("Use the isolated appliance fixture")
    subprocess.run(["useradd", "-g", "staff", "-M", "tc"], check=True)
    for tree in sorted(Path("/packages").iterdir()):
        if tree.name == "openssl":
            continue  # The stock executable and libraries are read-only mounts.
        subprocess.run(["cp", "-a", str(tree) + "/.", "/"], check=True)
    subprocess.run(["cp", "-a", "/alsa/.", "/"], check=True)
    for component in ("pcp", "pcp-base"):
        subprocess.run(["cp", "-a", "/original-build/cpp-player/stock-inspection/" + component + "/.", "/"], check=True)
    Path("/usr/local/etc/pcp").mkdir(parents=True, exist_ok=True)
    shutil.copyfile("/work/stock-pcp.cfg", "/usr/local/etc/pcp/pcp.cfg")
    with open("/usr/local/etc/pcp/pcp.cfg", "a") as config:
        config.write('\nINITPCP=999\nSQUEEZELITE="no"\n')  # Already-initialized disposable appliance.
    subprocess.run(["cp", "-a", "/work/stock-web/.", "/"], check=True)
    with open("/work/bootstrap.cpio", "rb") as source:
        subprocess.run(["/bin/busybox", "cpio", "-idmu"], stdin=source, cwd="/", check=True, capture_output=True)
    shutil.copyfile("/work/micropython", "/usr/bin/micropython")
    Path("/usr/bin/micropython").chmod(0o755)
    Path("/etc/sysconfig").mkdir(exist_ok=True)
    Path("/etc/sysconfig/tcedir").symlink_to("/work/layout/tce")
    Path("/tmp/tcloop").mkdir(exist_ok=True)
    Path("/tmp/tcloop/avahi").symlink_to("/packages/avahi")
    Path("/bin/sh").unlink()
    Path("/bin/sh").symlink_to("/bin/busybox")
    Path("/tmp/pcp-tools").mkdir(exist_ok=True)
    for applet in ("httpd", "timeout", "start-stop-daemon"):
        Path("/tmp/pcp-tools", applet).symlink_to("/bin/busybox")
    Path("/usr/sbin/httpd").symlink_to("/bin/busybox")
    root = Path("/work")
    online = sys.argv[3] == "online"
    if online:
        subprocess.run(["cp", "-a", "/work/curl/.", "/"], check=True)
    state = root / "layout/tce/sendspin"
    (root / "pcp.cfg").write_text('SQUEEZELITE="no"\nALSAeq="no"\n')
    (root / "asound.conf").write_text('pcm.null { type null hint { show on description "Null" } }\n')
    (root / "exitcheck").write_text('#!/bin/sh\n[ "$1" = reboot ] || exit 1\nprintf "reboot\\n" >> /work/rebooted\n')
    (root / "exitcheck").chmod(0o755)
    libraries = ["/usr/local/lib", "/pcp/lib", "/pcp/usr/lib", "/stock-openssl/usr/local/lib"]
    env = {**os.environ, "LD_LIBRARY_PATH": ":".join(libraries),
           "ALSA_CONFIG_PATH": str(root / "asound.conf"), "SENDSPIN_ASOUND_CONF": str(root / "asound.conf"),
           "SENDSPIN_STATE_DIR": str(state), "SENDSPIN_PCP_CONFIG": str(root / "pcp.cfg"),
           "SENDSPIN_START_STOP_DAEMON": "/tmp/pcp-tools/start-stop-daemon", "SENDSPIN_HTTPD": "/tmp/pcp-tools/httpd",
           "SENDSPIN_TIMEOUT_COMMAND": "/tmp/pcp-tools/timeout", "SENDSPIN_START_WAIT": "0.2",
           "SENDSPIN_UPDATE_STATE_ROOT": str(state), "SENDSPIN_UPDATE_REBOOT_COMMAND": str(root / "exitcheck"),
           "PATH": "/tmp/pcp-tools:" + os.environ["PATH"]}
    service = "/usr/local/etc/init.d/sendspin"
    updater = "/usr/local/bin/pcp-sendspin-update"
    fixture = json.loads((root / "fixture.json").read_text())
    sys.path[:0] = ["/original-build/cpp-player/reference-server", "/original-build/encrypted-player/venv/lib/python3.12/site-packages"]
    from aiohttp import web
    from aiosendspin.models.types import PairMethod, PairingCodeFormat
    from aiosendspin.noise.keys import Identity
    from aiosendspin.noise.pairing import PairingAttempt
    from aiosendspin.noise.trust_store import InMemoryServerPairingStore
    from aiosendspin.server import SendspinServer

    reference = SendspinServer(asyncio.get_running_loop(), Identity.generate(), "Update/pairing verification",
                               pairing_store=InMemoryServerPairingStore(), allow_unencrypted=False,
                               allow_noncompliant_clients=False)
    server_app = web.Application()
    server_app.router.add_get("/sendspin", reference.on_client_connect)
    reference_runner = web.AppRunner(server_app)
    await reference_runner.setup()
    await web.TCPSite(reference_runner, "127.0.0.1", 18927).start()

    async def wait(predicate):
        async with asyncio.timeout(15):
            while not predicate():
                await asyncio.sleep(0.05)

    async def command(*args):
        child = await asyncio.create_subprocess_exec(*map(str, args), env=env, stdout=asyncio.subprocess.PIPE,
                                                     stderr=asyncio.subprocess.PIPE)
        stdout, stderr = await asyncio.wait_for(child.communicate(), 20)
        if child.returncode:
            raise RuntimeError(str(args) + ": " + stderr.decode() + stdout.decode())
        return stdout.decode()

    def copy_generation(label):
        for role in ("runtime", "web"):
            if online:
                name = "pcp-sendspin.tcz" if role == "runtime" else "pcp-sendspin-www.tcz"
                selected = state / "updates/boot-selected" / name
                assert selected.read_bytes() == (root / label / (role + ".tcz")).read_bytes(), \
                    "Mounted fixture must come from the selected, verified extension bytes"
            subprocess.run(["cp", "-a", str(root / label / role) + "/.", "/"], check=True)

    copy_generation("A")
    await command("/bin/sh", "/usr/local/tce.installed/dbus")
    await command("/bin/sh", "/usr/local/tce.installed/avahi")
    await command(updater, "boot-select")
    await command("/bin/sh", "/usr/local/tce.installed/pcp-sendspin-www")
    await command("/usr/local/bin/pcp-sendspin-config", "set", "yes", "Update fixture", "127.0.0.1:18927", "null", "pcm", "100", "0", "48000", "16")
    (state / "sendspin-state.json").write_text('{"historical_go":true}\n')
    await command(service, "start")
    security = await command(service, "security-status")
    client_id = next(line.split("=", 1)[1] for line in security.splitlines() if line.startswith("client_id="))
    await wait(lambda: reference.get_client(client_id) is not None and reference.get_client(client_id).is_connected)
    pairing_task = None
    code_future = None

    async def start_pairing(request):
        nonlocal pairing_task, code_future
        assert pairing_task is None or pairing_task.done()
        code_future = asyncio.get_running_loop().create_future()
        ready = asyncio.Event()

        async def supply_code():
            ready.set()
            return await code_future

        attempt = PairingAttempt(method=PairMethod.DYNAMIC_PAIRING_CODE, pairing_format=PairingCodeFormat.DIGITS,
                                 pairing_code_provider=supply_code)
        pairing_task = asyncio.create_task(reference.initiate_pairing(client_id, attempt))
        await asyncio.wait_for(ready.wait(), 12)
        return web.json_response({"ready": True})

    async def cancel_pairing(request):
        await reference.end_pairing(client_id)
        try:
            await asyncio.wait_for(pairing_task, 10)
        except Exception:
            pass  # The expected user_cancelled result is checked through the player/browser.
        return web.json_response({"ended": True})

    async def submit_pairing(request):
        value = (await request.json())["code"]
        code_future.set_result(value)
        await asyncio.wait_for(pairing_task, 15)
        await wait(lambda: reference.get_client(client_id).is_paired)
        client = reference.get_client(client_id)
        await wait(lambda: client.role("player@v1") is not None)
        role = client.role("player@v1")
        role.set_volume(23)
        role.set_mute(True)
        await wait(lambda: role.volume == 23 and role.muted)
        return web.json_response({"paired": client.is_paired, "encrypted": client.connection.is_encrypted})

    def snapshot():
        return {str(path.relative_to(state)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in state.rglob("*") if path.is_file() and "updates" not in path.relative_to(state).parts
                and path.name != "web-token"}

    async def observe(request):
        return web.json_response({"status": json.loads(await command(updater, "status")),
                                  "pid": Path("/var/run/sendspin-player.pid").read_text(), "data": snapshot(),
                                  "rebooted": (root / "rebooted").exists(),
                                  "reboots": (root / "rebooted").read_text().count("reboot\n")
                                  if (root / "rebooted").exists() else 0})

    async def reboot(request):
        before = snapshot()
        await command(service, "stop")
        shutil.rmtree("/var/run/pcp-sendspin-updater")
        status = json.loads(await command(updater, "boot-select"))
        label, = (label for label in ("ABC" if online else "AB") if status["running"] == fixture[label])
        copy_generation(label)
        await command(service, "start")
        await wait(lambda: reference.get_client(client_id).is_connected)
        if sys.argv[3] == "pairing" or online:
            client = reference.get_client(client_id)
            await wait(lambda: client.is_paired and client.role("player@v1") is not None)
            role = client.role("player@v1")
            await wait(lambda: role.volume == 23 and role.muted)
            assert client.connection.is_encrypted
        assert snapshot() == before, "Simulated reboot changed persistent player data"
        return await observe(request)

    async def break_helpers(request):
        Path("/var/www/cgi-bin/sendspin.cgi").unlink()
        Path("/usr/local/bin/pcp-sendspin-config").unlink()
        return web.json_response({"broken": True})

    app = web.Application()
    if online:
        peer = runpy.run_path("/project/tests/fixtures/online-fixture.py")
        peer_runner = await peer["start_release_peer"](app, root, fixture["online_release"])
    app.router.add_get("/observe", observe)
    app.router.add_post("/boot", reboot)
    app.router.add_post("/break-helpers", break_helpers)
    app.router.add_post("/pair/start", start_pairing)
    app.router.add_post("/pair/cancel", cancel_pairing)
    app.router.add_post("/pair/submit", submit_pairing)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 18799).start()
    server = await asyncio.create_subprocess_exec("/bin/busybox", "httpd", "-f", "-p", "127.0.0.1:18800", "-h", "/var/www", env=env,
                                                 stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
    try:
        (root / "browser-ready").write_text("ready\n")
        async with asyncio.timeout(190 if online else 140):
            while not (root / "browser-done").exists():
                await asyncio.sleep(0.1)
        if (root / "browser-done").read_text().strip() != "0":
            raise RuntimeError("Browser workflow failed")
    finally:
        server.terminate()
        _, errors = await server.communicate()
        if errors:
            print(errors.decode(), file=sys.stderr)
        await command(service, "stop")
        await reference.close()
        await reference_runner.cleanup()
        await runner.cleanup()
        if online:
            await peer_runner.cleanup()


try:
    asyncio.run(main())
finally:
    if os.geteuid() == 0 and Path("/.dockerenv").exists():
        uid, gid = int(sys.argv[1]), int(sys.argv[2])
        for parent, directories, files in os.walk("/work", followlinks=False):
            for name in directories + files:
                os.chown(Path(parent) / name, uid, gid, follow_symlinks=False)
            os.chown(parent, uid, gid)
