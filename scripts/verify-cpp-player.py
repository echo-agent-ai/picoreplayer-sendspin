#!/usr/bin/env python3
"""Bounded C++ verification inside a network namespace containing only loopback."""

import argparse
import asyncio
import hashlib
import html
import json
import os
from pathlib import Path
import re
import select
import socket
import struct
import subprocess
import tempfile
import threading
import time
from urllib.parse import urlencode


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)


def smoke(player, root):
    version = subprocess.check_output([str(player), "--version"], text=True, timeout=5)
    state = root / "state"
    control = root / "control.sock"
    logfile = root / "player.log"
    config = root / "player.conf"
    config.write_text("name = pcp-cpp-isolated-smoke\noutput = null\nno-mdns = true\n")
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    with (root / "stderr.log").open("w") as log:
        process = subprocess.Popen(
            [str(player), "--config", str(config), "--state-dir", str(state),
             "--control-socket", str(control), "--port", str(port), "--logfile", str(logfile)],
            stdout=log, stderr=log,
        )
        try:
            deadline = time.monotonic() + 12
            status = None
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError(f"player exited before readiness: {process.returncode}")
                if control.exists():
                    result = subprocess.run(
                        [str(player), "status", "--config", str(config),
                         "--control-socket", str(control)],
                        capture_output=True, text=True, timeout=3,
                    )
                    if result.returncode == 0:
                        status = result.stdout
                        break
                time.sleep(0.05)
            if status is None:
                raise RuntimeError("control readiness timed out")
        finally:
            stop(process)
    if control.exists():
        raise RuntimeError("control socket survived player shutdown")
    return {
        "mode": "smoke", "version": version.strip(), "status": status,
        "exit_code": process.returncode, "control_socket_removed": True,
        "player_sha256": hashlib.sha256(player.read_bytes()).hexdigest(),
        "network": "isolated loopback namespace", "audio": "null; no physical DAC",
        "safety_acceptance": "not established by smoke",
    }


async def interop(player, root):
    from aiohttp import web
    from aiosendspin.audio.format import AudioFormat
    from aiosendspin.models.types import PairMethod
    from aiosendspin.noise.keys import Identity
    from aiosendspin.noise.pairing import PairingAttempt
    from aiosendspin.noise.pairing_token import decode_psk_token
    from aiosendspin.noise.trust_store import InMemoryServerPairingStore, PskCategory
    from aiosendspin.server import SendspinServer

    if os.geteuid() != 0 or not Path("/.dockerenv").exists():
        raise RuntimeError("interop needs the disposable appliance container with tc:staff")
    import pwd
    account = pwd.getpwnam("tc")
    root.chmod(0o755)
    state = root / "state"
    control = root / "control"
    config_tool = "/usr/local/bin/pcp-sendspin-config"
    service = "/usr/local/etc/init.d/sendspin"
    cgi = "/var/www/cgi-bin/sendspin.cgi"
    pcp_config = root / "pcp.cfg"
    pcp_config.write_text('SQUEEZELITE="no"\nALSAeq="no"\n')
    fifo = root / "pcm.fifo"
    os.mkfifo(fifo, 0o600)
    os.chown(fifo, account.pw_uid, account.pw_gid)
    fd = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
    asound = root / "asound.conf"
    asound.write_text(
        'pcm.pcpverify { type plug slave { pcm "capture" format S16_LE rate 48000 channels 2 }\n'
        ' hint { show on description "Isolated encrypted verification" } }\n'
        f'pcm.capture {{ type file slave.pcm {{ type null }} file "{fifo}" format "raw" }}\n'
    )
    env = {**os.environ, "ALSA_CONFIG_PATH": str(asound), "SENDSPIN_ASOUND_CONF": str(asound),
           "SENDSPIN_STATE_DIR": str(state), "SENDSPIN_CONTROL_DIR": str(control),
           "SENDSPIN_DAEMON": str(player), "SENDSPIN_PLAYER": str(player),
           "SENDSPIN_CONFIG_TOOL": config_tool, "SENDSPIN_SERVICE": service,
           "SENDSPIN_PCP_CONFIG": str(pcp_config), "SENDSPIN_RUN_AS": "tc:staff",
           "SENDSPIN_VALIDATE_AS": "tc:staff", "SENDSPIN_START_WAIT": "0.2",
           "SENDSPIN_HTTPD": "/tmp/pcp-tools/httpd",
           "SENDSPIN_START_STOP_DAEMON": "/tmp/pcp-tools/start-stop-daemon",
           "SENDSPIN_TIMEOUT_COMMAND": "/tmp/pcp-tools/timeout",
           "SENDSPIN_WATCHDOG_TICKS": "1", "SENDSPIN_WATCHDOG_INTERVAL": "0"}
    for key, filename in {
        "SENDSPIN_PIDFILE": "player.pid", "SENDSPIN_SQUEEZELITE_PIDFILE": "squeezelite.pid",
        "SENDSPIN_STOP_MARKER": "stopped", "SENDSPIN_SECURITY_LOCK": "security.lock",
        "SENDSPIN_SECURITY_PIDFILE": "security.pid", "SENDSPIN_LOGFILE": "player.log",
        "SENDSPIN_DEVICE_LIST_LOCK": "devices.lock", "SENDSPIN_DEVICE_LIST_PIDFILE": "devices.pid",
        "SENDSPIN_WATCHDOG_STATE_FILE": "watchdog.state", "SENDSPIN_WATCHDOG_GIVEUP_MARKER": "gave-up",
    }.items():
        env[key] = str(root / filename)
    env.pop("SENDSPIN_SKIP_PLAYER_VALIDATION", None)
    (root / "pcp-functions").write_text(
        'HTTPD=/tmp/pcp-tools/httpd\n'
        'pcp_html_head() { printf "Content-Type: text/html\\r\\n\\r\\n<html><body>"; }\n'
        'pcp_picoreplayers_toolbar() { :; }\npcp_controls() { :; }\npcp_banner() { :; }\n'
        'pcp_navigation() { :; }\npcp_footer() { :; }\npcp_copyright() { :; }\n'
    )

    async def command(*arguments, input=None, extra=None):
        process = await asyncio.create_subprocess_exec(
            *map(str, arguments), cwd=root, env={**env, **(extra or {})},
            stdin=asyncio.subprocess.PIPE if input is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(input.encode() if input is not None else None), 18)
        except BaseException:
            process.kill()
            await process.wait()
            raise
        if process.returncode:
            raise RuntimeError(f"command {Path(arguments[0]).name} failed: {stderr.decode()}")
        return stdout.decode()

    async def wait(predicate, description, timeout=15):
        try:
            async with asyncio.timeout(timeout):
                while not predicate():
                    await asyncio.sleep(0.05)
        except TimeoutError as error:
            raise RuntimeError(f"timed out awaiting {description}") from error

    csrf = ""

    async def page(action=None, **values):
        body = urlencode({"ACTION": action, "CSRF_TOKEN": csrf, **values}) if action else ""
        return await command(cgi, input=body, extra={
            "REQUEST_METHOD": "POST" if action else "GET", "QUERY_STRING": "",
            "CONTENT_TYPE": "application/x-www-form-urlencoded", "CONTENT_LENGTH": str(len(body.encode())),
        })

    done = threading.Event()
    captured = bytearray()

    def capture():
        while not done.is_set():
            if not select.select([fd], [], [], 0.05)[0]:
                continue
            data = os.read(fd, 1920)
            if len(captured) < 384000:
                captured.extend(data)
            done.wait(len(data) / 192000)

    reader = threading.Thread(target=capture, daemon=True)
    reader.start()
    store = InMemoryServerPairingStore()
    server = SendspinServer(asyncio.get_running_loop(), Identity.generate(), "pCP C++ verification",
                            pairing_store=store, allow_unencrypted=False, allow_noncompliant_clients=False)
    app = web.Application()
    app.router.add_get("/sendspin", server.on_client_connect)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    address = f"127.0.0.1:{runner.addresses[0][1]}"
    receipts = {}
    try:
        await command(config_tool, "set", "no", "pCP C++ verification", address, "pcpverify", "pcm", "100", "0", "48000", "16")
        csrf = (await command(config_tool, "web-token")).strip()
        await page()
        assert not (state / "cpp-state").exists(), "GET created player identity"
        token_page = await page("Pairing token")
        token_match = re.search(r"SP:0[A-Z3-79]{103}", html.unescape(token_page))
        assert token_match, "protected stopped token action failed"
        token = decode_psk_token(token_match.group())
        client_id = token.client_id
        assert not Path(env["SENDSPIN_PIDFILE"]).exists() and not (state / "enabled").exists()
        receipts["stopped_token_did_not_enable_or_start"] = True
        state_file = state / "cpp-state/state"
        before = state_file.read_bytes()
        values = dict(ENABLED="no", NAME="pCP C++ verification", SERVER=address, AUDIO_DEVICE="pcpverify",
                      CODEC="pcm", BUFFER_MS="100", OUTPUT_DELAY_MS="0", MAX_SAMPLE_RATE="48000", MAX_BIT_DEPTH="16")
        assert "configuration saved" in (await page("Save", **values)).lower()
        assert state_file.read_bytes() == before
        config_before = (state / "sendspin-cli.conf").read_bytes()
        assert 'class="error"' in await page("Save", **{**values, "BUFFER_MS": "2001"})
        assert state_file.read_bytes() == before and (state / "sendspin-cli.conf").read_bytes() == config_before
        receipts["config_validation_preserved_state"] = True
        start_page = await page("Save", **{**values, "ENABLED": "yes"})
        assert "Starting Sendspin" in start_page, html.unescape("; ".join(re.findall(r'<p class="error">(.*?)</p>', start_page, re.S)))
        await wait(lambda: server.get_client(client_id) is not None and server.get_client(client_id).is_connected,
                   "encrypted connection")
        client = server.get_client(client_id)
        assert client.connection_security.psk_category == PskCategory.SENTINEL
        pid_before = Path(env["SENDSPIN_PIDFILE"]).read_text()
        assert token_match.group() in await page("Pairing token")
        assert Path(env["SENDSPIN_PIDFILE"]).read_text() == pid_before
        await asyncio.wait_for(server.initiate_pairing(client_id, PairingAttempt(
            method=PairMethod.PAIRING_PSK, pairing_psk=token.pairing_psk, client_id=client_id)), 15)
        await wait(lambda: client.is_paired and client.available and client.role("player@v1") is not None, "token pairing")
        receipts["strict_encrypted_token_pairing"] = True
        role = client.role("player@v1")
        formats = client.info.player_support.supported_formats
        assert formats and all(f.sample_rate <= 48000 and f.bit_depth <= 16 for f in formats)
        receipts["advertised_caps"] = {"sample_rate": 48000, "bit_depth": 16}

        async def stream_pcm(label, peak):
            await asyncio.sleep(0.3)
            captured.clear()
            stream = client.group.start_stream()
            pcm = struct.pack("<hh", 4096, -4096) * 24000
            for _ in range(4):
                stream.prepare_audio(pcm, AudioFormat(sample_rate=48000, bit_depth=16, channels=2))
                await stream.commit_audio()
                await asyncio.sleep(0.25)
            await wait(lambda: len(captured) >= 19200, label + " PCM")
            samples = [v[0] for v in struct.iter_unpack("<h", bytes(captured[:len(captured) // 2 * 2]))]
            observed = max(abs(v) for v in samples)
            assert observed <= peak, f"{label}: peak {observed} exceeds {peak}"
            if peak:
                assert sum(abs(v) == peak for v in samples) >= 2000, f"{label}: no expected attenuated PCM"
            receipts[label] = {"samples": len(samples), "peak": observed, "expected_max": peak}
            await client.group.stop()

        await wait(lambda: role.volume == 0, "fresh zero state")
        await stream_pcm("fresh_zero_pcm", 0)
        role.set_volume(23)
        await wait(lambda: role.volume == 23, "accepted volume")
        await stream_pcm("accepted_23_pcm", 452)
        await page("Restart")
        await wait(lambda: server.get_client(client_id).is_connected and server.get_client(client_id).is_paired, "trusted restart")
        client = server.get_client(client_id)
        role = client.role("player@v1")
        await wait(lambda: role.volume == 23, "restored volume")
        await stream_pcm("restored_23_first_pcm", 452)
        role.set_mute(True)
        await wait(lambda: role.muted, "accepted mute")
        await page("Restart")
        await wait(lambda: server.get_client(client_id).is_connected and server.get_client(client_id).is_paired, "muted restart")
        client = server.get_client(client_id)
        role = client.role("player@v1")
        await wait(lambda: role.muted and role.volume == 23, "restored mute")
        await stream_pcm("restored_muted_first_pcm", 0)
        status = await command(service, "security-status")
        assert f"client_id={client_id}" in status and "paired=yes" in status
        assert "SP:" not in await page()
        await page("Reset pairings")
        status = await command(service, "security-status")
        assert f"client_id={client_id}" in status and "paired=no" in status
        await asyncio.sleep(1)
        current = server.get_client(client_id)
        assert not (current.is_connected and current.is_paired), "old trust survived reset"
        receipts["reset_removed_trust_preserved_identity"] = True
        await page("Stop")
        await command(service, "allow-unpaired")
        assert "allow_unpaired=yes" in await command(service, "security-status")
        await command(service, "require-pairing")
        assert "allow_unpaired=no" in await command(service, "security-status")
        await command("/usr/local/bin/pcp-sendspin-watchdog")
        assert not Path(env["SENDSPIN_PIDFILE"]).exists() and not (control / "control.sock").exists()
        assert "SP:" not in Path(env["SENDSPIN_LOGFILE"]).read_text()
        assert (state / "cpp-state").stat().st_mode & 0o777 == 0o700
        assert state_file.stat().st_mode & 0o777 == 0o600
        receipts["explicit_stop_watchdog_suppressed_cleanup"] = True
        receipts["private_state_and_no_routine_tokens"] = True
        receipts["player_sha256"] = hashlib.sha256(player.read_bytes()).hexdigest()
        receipts["physical_hardware"] = "not exercised"
        return receipts
    finally:
        try:
            await command(service, "stop")
        finally:
            done.set()
            reader.join(timeout=2)
            os.close(fd)
            await server.close()
            await runner.cleanup()
        if Path(env["SENDSPIN_LOGFILE"]).exists():
            # Logs never intentionally contain tokens; redact defensively on a failed run too.
            text = Path(env["SENDSPIN_LOGFILE"]).read_text()
            (root.parent / "interop-player.log").write_text(re.sub(r"SP:[A-Z0-9]+", "[redacted]", text))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", type=Path, required=True)
    parser.add_argument("--mode", choices=["smoke", "interop"], required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if set(os.listdir("/sys/class/net")) != {"lo"}:
        parser.error("run in an isolated network namespace, e.g. Docker --network none")
    if args.output.exists():
        parser.error("refusing to overwrite an existing receipt")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cpp-smoke-", dir=args.output.parent) as temporary:
        root = Path(temporary).resolve()
        report = smoke(args.player.resolve(), root) if args.mode == "smoke" else asyncio.run(interop(args.player.resolve(), root))
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
