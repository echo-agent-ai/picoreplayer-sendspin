#!/usr/bin/env python3
"""Run the production player through an isolated, paced ALSA file sink.

Implements verify-encrypted-player.py's probe arguments. Set
PCP_VERIFY_PLAYER to the candidate executable. The custom ALSA configuration
defines only a file/null sink, so the test cannot play through a physical DAC.
"""

import argparse
import json
import os
from pathlib import Path
import select
import signal
import struct
import subprocess
import tempfile
import threading


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", required=True)
    parser.add_argument("--security-dir", required=True)
    parser.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args()
    player = Path(os.environ["PCP_VERIFY_PLAYER"]).resolve()
    done = threading.Event()
    errors = []
    process = None
    with tempfile.TemporaryDirectory(prefix="alsa-probe-", dir=args.receipt.parent) as temporary:
        root = Path(temporary)
        fifo = root / "pcm.fifo"
        os.mkfifo(fifo, 0o600)
        fd = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
        config = root / "asound.conf"
        config.write_text(
            'pcm.pcpverify {\n type plug\n slave { pcm "capture" format S16_LE rate 48000 channels 2 }\n'
            ' hint { show on description "Isolated encrypted verification" }\n}\n'
            f'pcm.capture {{ type file slave.pcm {{ type null }} file "{fifo}" format "raw" }}\n'
        )
        yaml = root / "player.yaml"
        yaml.write_text('name: "Encrypted ALSA verification"\ndaemon: true\n')
        volume = root / "player-state.json"
        volume.write_text('{"version":1,"volume":100,"muted":false}\n')
        volume.chmod(0o600)

        def capture():
            matched = 0
            pending = b""
            written = False
            try:
                while not done.is_set():
                    if not select.select([fd], [], [], 0.05)[0]:
                        continue
                    data = os.read(fd, 1920)  # 10 ms at 48 kHz, stereo S16_LE.
                    if not data:
                        continue
                    pending += data
                    count = len(pending) // 4 * 4
                    for left, right in struct.iter_unpack("<hh", pending[:count]):
                        if (left, right) == (4096, -4096):
                            matched += 2
                    pending = pending[count:]
                    if matched >= 9600 and not written:
                        result = {
                            "samples": matched, "pcm_matches": True,
                            "sample_rate": 48000, "channels": 2,
                            "sink": "production player -> ALSA plug/file -> paced FIFO",
                            "physical_audio": False,
                        }
                        temporary_receipt = args.receipt.with_suffix(".tmp")
                        temporary_receipt.write_text(json.dumps(result))
                        temporary_receipt.replace(args.receipt)
                        written = True
                    # null is unclocked; pacing the FIFO reader bounds production
                    # and memory while exercising the real ALSA write path.
                    done.wait(len(data) / 192000)
            except Exception as error:
                errors.append(str(error))
                done.set()

        reader = threading.Thread(target=capture, daemon=True)
        reader.start()
        original_handlers = {}

        def terminate(_signum, _frame):
            if process is not None and process.poll() is None:
                process.terminate()

        for sig in (signal.SIGINT, signal.SIGTERM):
            original_handlers[sig] = signal.signal(sig, terminate)
        try:
            process = subprocess.Popen(
                [str(player), "--daemon", "--no-reconnect", "--server", args.server,
                 "--config", str(yaml), "--security-dir", args.security_dir,
                 "--state-file", str(volume), "--audio-device", "pcpverify",
                 "--max-sample-rate", "48000", "--max-bit-depth", "16",
                 "--preferred-codec", "pcm"],
                env={**os.environ, "ALSA_CONFIG_PATH": str(config)},
            )
            try:
                status = process.wait(timeout=45)
            except subprocess.TimeoutExpired:
                process.terminate()
                status = 1
            if errors:
                raise RuntimeError(errors[0])
            return status
        finally:
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            done.set()
            reader.join(timeout=2)
            os.close(fd)
            for sig, handler in original_handlers.items():
                signal.signal(sig, handler)


if __name__ == "__main__":
    raise SystemExit(main())
