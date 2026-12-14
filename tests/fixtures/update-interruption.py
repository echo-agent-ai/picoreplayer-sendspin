"""Terminate an actual update writer at named I/O boundaries, test-only."""

import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "pcp_sendspin"), str(ROOT / "overlay/bootstrap/usr/local/share/pcp-sendspin-updater")]
import store

state, run, trust, bundle, generation, barrier, marker = sys.argv[1:]


def interrupt():
    Path(marker).write_text(barrier)
    os._exit(73)


real_rename = os.rename


def rename(source, destination):
    if destination == state + "/updates/selection.json" and barrier == "before-selection":
        interrupt()
    result = real_rename(source, destination)
    if destination == state + "/updates/selection.json" and barrier == "after-selection":
        interrupt()
    return result


class InterruptedUpload:
    def __init__(self, stream):
        self.stream = stream
        self.bytes_read = 0

    def read(self, size):
        if self.bytes_read > 1024:
            interrupt()
        data = self.stream.read(size)
        self.bytes_read += len(data)
        return data


os.rename = rename
updater = store.Store(state, run, trust)
if barrier == "upload":
    with open(bundle, "rb") as source:
        updater.receive(InterruptedUpload(source), os.stat(bundle).st_size)
else:
    updater.install(generation)
raise AssertionError("Writer did not reach interruption boundary")
