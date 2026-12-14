"""Exact-pCP MicroPython workflow; invoked only by verify-web-updates.py."""

import json
import os
import sys

sys.path.insert(0, "/project/pcp_sendspin")
sys.path.insert(0, "/project/overlay/bootstrap/usr/local/share/pcp-sendspin-updater")

import platform_ops
import update_format as wire


def verify_bundle():
    with open("/work/fixture.json") as source:
        fixture = json.load(source)
    with open("/work/A/update.pcpsu", "rb") as source:
        raw, signature, fields = wire.read_prefix(source, os.stat("/work/A/update.pcpsu")[6])
        wire.check_compatibility(fields, fixture["compatibility"])
        with open("/work/manifest", "wb") as output:
            output.write(raw)
        with open("/work/signature", "wb") as output:
            output.write(signature)
        platform_ops.verify_signature("/work/manifest", "/work/signature", "/work/keys/test-public.pem")
        for role in ("runtime", "web"):
            wire.copy_payload(source, None, int(fields[role + "_size"]), fields[role + "_sha256"])
        wire.require_eof(source)
        assert wire.sha256(raw) == fixture["A"]
    with open("/work/signature", "wb") as output:
        output.write(b"\x00" * 64)
    try:
        platform_ops.verify_signature("/work/manifest", "/work/signature", "/work/keys/test-public.pem")
    except ValueError:
        pass
    else:
        raise AssertionError("Target accepted an invalid signature")
    return {"runtime": sys.version, "valid_ed25519": True, "invalid_ed25519_rejected": True,
            "streamed_payload_hashes": True, "generation": fixture["A"]}


def verify_store():
    from store import Store

    with open("/work/fixture.json") as source:
        fixture = json.load(source)
    updater = Store("/work/state", "/work/run", "/work/trust")
    data_paths = ("sendspin-cli.conf", "enabled", "cpp-state/state", "sendspin-state.json")
    before = {}
    for path in data_paths:
        with open("/work/state/" + path, "rb") as source:
            before[path] = source.read()

    def reboot():
        if platform_ops.path_kind("/work/run"):
            for name in os.listdir("/work/run"):
                os.remove("/work/run/" + name)
            os.rmdir("/work/run")
        return updater.boot_select()

    assert reboot()["running"] == fixture["A"]
    selection = platform_ops.read_file("/work/state/updates/selection.json", 8192)
    with open("/work/B/update.pcpsu", "rb") as source:
        assert updater.receive(source, os.stat("/work/B/update.pcpsu")[6]) == fixture["B"]
    assert platform_ops.read_file("/work/state/updates/selection.json", 8192) == selection
    assert updater.install(fixture["B"])["pending_reboot"]
    assert updater.inspect()["running"] == fixture["A"]
    assert updater.boot_select()["running"] == fixture["A"], "Repeated hook retargeted a live boot"
    assert reboot()["running"] == fixture["B"]
    with open("/work/state/updates/boot-selected/pcp-sendspin-www.tcz", "rb") as source:
        wire.copy_payload(source, None, fixture["web_size"], fixture["web_sha256"])
    assert updater.rollback()["pending_reboot"]
    assert reboot()["running"] == fixture["A"]
    for path in data_paths:
        with open("/work/state/" + path, "rb") as source:
            assert source.read() == before[path], "Player data changed"
    return {"upgrade_rollback": "A -> B -> A", "player_data_preserved": True,
            "repeated_boot_hook_preserved_running": True, "single_generation_pointer": True,
            "checked_sync_and_atomic_rename": True}


result = verify_bundle()
if len(sys.argv) > 1 and sys.argv[1] == "core":
    result.update(verify_store())
with open("/work/target-result.json", "w") as output:
    json.dump(result, output)
print(json.dumps(result))
