#!/usr/bin/env python3
"""Isolated current-aiosendspin interoperability gate (no hardware audio claim).

Run with the project-local Python environment and a built production Receiver
probe. A fresh temporary identity is used; no LAN discovery or live MA access.
"""

import argparse
import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path
import struct
import tempfile

from aiohttp import web
from aiosendspin.audio.format import AudioFormat
from aiosendspin.models.types import PairMethod
from aiosendspin.noise.keys import Identity
from aiosendspin.noise.pairing import PairingAttempt
from aiosendspin.noise.pairing_token import decode_token
from aiosendspin.noise.trust_store import InMemoryServerPairingStore, PskCategory
from aiosendspin.server import SendspinServer


async def wait_until(predicate, process, description, timeout=15):
    async with asyncio.timeout(timeout):
        while not predicate():
            if process.returncode is not None:
                raise RuntimeError(f"probe exited ({process.returncode}) while waiting for {description}")
            await asyncio.sleep(0.05)


async def stop(process):
    if process is None or process.returncode is not None:
        return
    process.terminate()
    try:
        await asyncio.wait_for(process.wait(), 5)
    except TimeoutError:
        process.kill()
        await process.wait()


async def command(player, state, action):
    process = await asyncio.create_subprocess_exec(
        str(player), "--security-dir", str(state), "--security-command", action,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), 10)
    finally:
        await stop(process)
    if process.returncode:
        raise RuntimeError(f"security {action} failed: {stderr.decode()}")
    return stdout.decode().strip()


async def verify(args, root):
    store = InMemoryServerPairingStore()
    server = SendspinServer(
        asyncio.get_running_loop(), Identity.generate(), "piCore encrypted verification",
        pairing_store=store, allow_unencrypted=False, allow_noncompliant_clients=False,
    )
    app = web.Application()
    app.router.add_get("/sendspin", server.on_client_connect)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    address = f"127.0.0.1:{runner.addresses[0][1]}"
    process = None
    receipts = {}
    log_path = args.output.with_suffix(".log")
    log_handle = log_path.open("w")
    try:
        state = root / "security"
        if args.legacy:
            process = await asyncio.create_subprocess_exec(
                str(args.player), "--daemon", "--no-reconnect", "--server", address,
                "--config", str(root / "player.yaml"),
                "--state-file", str(root / "player-state.json"),
                stdout=log_handle, stderr=log_handle,
            )
            await asyncio.wait_for(process.wait(), 15)
            assert process.returncode != 0, "legacy client unexpectedly succeeded"
            assert not server.connected_clients, "legacy client admitted by encrypted peer"
            log_handle.flush()
            text = log_path.read_text()
            assert "handshake" in text.lower(), "legacy rejection did not reach handshake"
            return {"legacy_rejected": True, "allow_unencrypted": False}

        # Explicit generation, with the secret kept only in private temporary state.
        token = decode_token(await command(args.player, state, "pairing-token"))
        client_id = token.client_id
        receipt = root / "pcm.json"

        async def launch():
            receipt.unlink(missing_ok=True)
            return await asyncio.create_subprocess_exec(
                str(args.probe), "--server", address, "--security-dir", str(state),
                "--receipt", str(receipt), stdout=log_handle, stderr=log_handle,
            )

        process = await launch()
        await wait_until(lambda: server.get_client(client_id) is not None and
                         server.get_client(client_id).is_connected, process, "encrypted connection")
        client = server.get_client(client_id)
        assert client.connection_security.psk_category == PskCategory.SENTINEL
        receipts["encrypted_unpaired"] = True
        await server.trust_unpaired(client_id)
        await wait_until(lambda: client.available and client.role("player@v1") is not None,
                         process, "player activation")

        async def stream_pcm():
            stream = client.group.start_stream()
            pcm = struct.pack("<hh", 4096, -4096) * 24000
            stream.prepare_audio(pcm, AudioFormat(sample_rate=48000, bit_depth=16, channels=2))
            await stream.commit_audio()
            if args.debug:
                logging.info("peer initial_state_received=%s pending_binary=%d queued_roles=%s",
                             client.connection._initial_state_received,
                             len(client.connection._pending_binary),
                             {k: len(v) for k, v in client.connection._role_queues.items()})
            for _ in range(1, args.stream_commits):
                await asyncio.sleep(0.25)
                stream.prepare_audio(pcm, AudioFormat(sample_rate=48000, bit_depth=16, channels=2))
                await stream.commit_audio()
            await wait_until(receipt.exists, process, "decoded PCM receipt")
            data = json.loads(receipt.read_text())
            assert data["pcm_matches"] and data["samples"] >= 9600
            await client.group.stop()
            return data

        receipts["unpaired_pcm"] = await stream_pcm()
        await asyncio.wait_for(server.initiate_pairing(
            client_id, PairingAttempt(method=PairMethod.PAIRING_PSK, pairing_psk=token.pairing_psk)
        ), 15)
        await wait_until(lambda: client.is_paired, process, "paired connection")
        assert await store.record_by_client_id(client_id) is not None
        receipts["token_pairing"] = True

        await stop(process)
        await wait_until(lambda: not client.is_connected, NoneProcess(), "disconnect")
        status = await command(args.player, state, "status")
        assert "paired=yes" in status
        assert f"client_id={client_id}" in status
        await command(args.player, state, "require-pairing")
        process = await launch()
        await wait_until(lambda: server.get_client(client_id) is not None and
                         server.get_client(client_id).is_paired, process, "trusted reconnect")
        client = server.get_client(client_id)
        receipts["trusted_reconnect"] = True
        receipts["paired_pcm"] = await stream_pcm()

        await server.unpair(client_id)
        await wait_until(lambda: not client.is_paired, NoneProcess(), "remote unpair")
        await stop(process)
        status = await command(args.player, state, "status")
        assert "paired=no" in status
        await command(args.player, state, "reset-pairings")
        reset_status = await command(args.player, state, "status")
        assert f"client_id={client_id}" in reset_status
        assert "paired=no" in reset_status
        receipts["unpair_preserves_identity"] = True
        receipts["allow_unencrypted"] = False
        receipts["allow_noncompliant_clients"] = False
        receipts["player_sha256"] = hashlib.sha256(args.player.read_bytes()).hexdigest()
        receipts["probe_sha256"] = hashlib.sha256(args.probe.read_bytes()).hexdigest()
        receipts["hardware_audio"] = "not tested: no physical DAC or loudspeaker"
        return receipts
    finally:
        await stop(process)
        await server.close()
        await runner.cleanup()
        log_handle.close()


class NoneProcess:
    """Condition wait without a child-liveness check during deliberate teardown."""
    returncode = None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player", required=True, type=Path)
    parser.add_argument("--probe", type=Path)
    parser.add_argument("--legacy", action="store_true")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--stream-commits", type=int, default=1)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not args.legacy and args.probe is None:
        parser.error("--probe is required unless --legacy")
    args.player = args.player.resolve()
    if args.probe:
        args.probe = args.probe.resolve()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO)
    with tempfile.TemporaryDirectory(prefix="pcp-secure-", dir=args.output.parent) as work:
        os.chmod(work, 0o700)
        receipt = asyncio.run(verify(args, Path(work)))
    args.output.write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
