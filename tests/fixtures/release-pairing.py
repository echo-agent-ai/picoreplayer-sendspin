"""Runs only inside verify-release-pairing's read-only, loopback-only ARM64 container."""
import asyncio
from contextlib import asynccontextmanager, contextmanager
import hashlib
import json
import os
from pathlib import Path
import select
import struct
import subprocess
import threading

from aiohttp import web
from aiosendspin.audio.format import AudioFormat
from aiosendspin.models.types import PairMethod
from aiosendspin.noise.keys import Identity
from aiosendspin.noise.pairing import PairingAttempt
from aiosendspin.noise.pairing_token import decode_psk_token
from aiosendspin.noise.trust_store import InMemoryServerPairingStore, PskCategory
from aiosendspin.server import SendspinServer


async def until(check, label):
    try:
        async with asyncio.timeout(18):
            while not (value := check()):
                await asyncio.sleep(.05)
            return value
    except TimeoutError as error:
        raise RuntimeError("Timed out: " + label) from error


@contextmanager
def capture_pcm():
    # Pace the ALSA null/file sink like a stereo 48 kHz DAC and bound memory use.
    fifo = Path("/tmp/samples")
    os.mkfifo(fifo, 0o600)
    fd = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
    os.chown(fifo, 65534, 65534)
    data = bytearray()
    done = threading.Event()

    def read():
        while not done.is_set():
            if select.select([fd], [], [], .05)[0]:
                part = os.read(fd, 1920)
                if len(data) < 384000:
                    data.extend(part)
                done.wait(len(part) / 192000)

    reader = threading.Thread(target=read)
    reader.start()
    try:
        yield data
    finally:
        done.set()
        reader.join()
        os.close(fd)


async def play(client, data, expected_peak):
    await asyncio.sleep(.3)
    data.clear()
    stream = client.group.start_stream()
    pcm = struct.pack("<hh", 4096, -4096) * 24000
    try:
        for _ in range(4):
            stream.prepare_audio(pcm, AudioFormat(sample_rate=48000, bit_depth=16, channels=2))
            await stream.commit_audio()
            await asyncio.sleep(.25)
        await until(lambda: len(data) >= 19200, "ALSA PCM")
        # A non-silent source must be attenuated at 23%, and exactly silent at zero/mute.
        samples = [abs(v) for v, in struct.iter_unpack("<h", bytes(data[:len(data) // 2 * 2]))]
        peak = max(samples)
        if peak != expected_peak or samples.count(expected_peak) < 2000:
            raise RuntimeError(f"Incorrect PCM peak: got {peak}, expected {expected_peak}")
        return {"samples": len(samples), "peak": peak}
    finally:
        await client.group.stop()


async def run():
    if set(os.listdir("/sys/class/net")) != {"lo"} or not Path("/.dockerenv").exists():
        raise RuntimeError("Isolated Docker network required")
    player_home = Path("/tmp/player")
    player_home.mkdir(mode=0o700)
    os.chown(player_home, 65534, 65534)
    server = SendspinServer(asyncio.get_running_loop(), Identity.generate(), "release-state-compatibility",
                            pairing_store=InMemoryServerPairingStore(), allow_unencrypted=False,
                            allow_noncompliant_clients=False)
    app = web.Application()
    app.router.add_get("/sendspin", server.on_client_connect)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    Path("/tmp/player.conf").write_text(
        f"server = 127.0.0.1:{runner.addresses[0][1]}\nname = Release verification\n"
        "output = verify\nno-mdns = true\npreferred-codec = pcm\nallow-unpaired = false\n"
        "buffer-ms = 100\nmax-sample-rate = 48000\nmax-bit-depth = 16\n"
    )
    Path("/tmp/asound.conf").write_text(
        'pcm.verify { type plug slave { pcm "capture" format S16_LE rate 48000 channels 2 }\n'
        ' hint { show on description "Release verification" } }\n'
        'pcm.capture { type file slave.pcm { type null } file "/tmp/samples" format "raw" }\n'
    )
    libs = ["/stock/lib", "/stock/usr/lib", "/alsa/lib"]
    libs += [str(p / "usr/local/lib") for p in sorted(Path("/packages").iterdir())]
    flags = ["--config", "/tmp/player.conf", "--state-dir", "/tmp/player/state",
             "--control-socket", "/tmp/player/control.sock"]
    # Child processes get no inherited pipes, server credentials, host mounts with write access,
    # or ptrace capability. Tokens and raw state live only in container memory/private tmpfs.
    child = dict(user=65534, group=65534, extra_groups=[], cwd="/tmp", stdin=subprocess.DEVNULL,
                 stderr=subprocess.DEVNULL, env={"HOME": str(player_home), "ALSA_CONFIG_PATH": "/tmp/asound.conf"})

    def command(label, *args):
        return ["/stock/lib/ld-linux-aarch64.so.1", "--library-path", ":".join(libs),
                "/players/" + label, *args, *flags]

    token = decode_psk_token(subprocess.check_output(command("previous", "--offline-action", "token"),
                                                     **child, text=True, timeout=8).strip())
    identity = token.client_id
    def connected():
        client = server.get_client(identity)
        return client if client and client.is_connected and client.connection.is_encrypted else None

    @asynccontextmanager
    async def session(label, pair=False):
        player = subprocess.Popen(command(label), **child, stdout=subprocess.DEVNULL)
        try:
            client = await until(connected, label + " encrypted connection to original identity")
            if pair:
                if client.connection_security.psk_category != PskCategory.SENTINEL:
                    raise RuntimeError("Previous player was already paired")
                await asyncio.wait_for(server.initiate_pairing(identity, PairingAttempt(
                    method=PairMethod.PAIRING_PSK, pairing_psk=token.pairing_psk, client_id=identity)), 18)
            def trusted():
                peer = connected()
                return peer if peer and peer.is_paired and peer.available and peer.role("player@v1") else None
            yield await until(trusted, label + " long-term PSK")
        finally:
            player.terminate()
            try:
                await asyncio.to_thread(player.wait, 6)
            except subprocess.TimeoutExpired:
                player.kill()
                player.wait()
                raise
        await until(lambda: not connected(), label + " disconnected before switching player")

    results = []
    try:
        with capture_pcm() as samples:
            for label, stage, volume, muted, peak in (
                ("previous", "initial_pair", 0, False, 0), ("candidate", "upgrade", 23, False, 452),
                ("candidate", "restart", 17, True, 0), ("previous", "rollback", 17, True, 0),
            ):
                async with session(label, pair=stage == "initial_pair") as client:
                    role = client.role("player@v1")
                    await until(lambda: role.volume == volume and role.muted == muted, stage + " restored gain")
                    observed = await play(client, samples, peak)
                    results.append(dict(stage=stage, encrypted=client.connection.is_encrypted, volume=role.volume,
                                        muted=role.muted, psk=client.connection_security.psk_category.value, pcm=observed))
                    if stage in ("initial_pair", "upgrade"):
                        target = 23 if stage == "initial_pair" else 17
                        role.set_volume(target)
                        await until(lambda: role.volume == target, stage + " accepted volume")
                    if stage == "upgrade":
                        role.set_mute(True)
                        await until(lambda: role.muted, "accepted mute")
        return {"identity_sha256": hashlib.sha256(identity.encode()).hexdigest(), "stages": results,
                "pairing_attempts": 1, "server": "aiosendspin 10.0.0", "network": "loopback only",
                "audio": "captured PCM; no physical DAC"}
    finally:
        await server.close()
        await runner.cleanup()


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run())))
