"""Exercise the actual bootstrap archive/hooks and tc loader admission in Docker."""

import hashlib
import json
import os
from pathlib import Path
import pwd
import shutil
import subprocess
import sys


def main():
    if os.geteuid() != 0 or not Path("/.dockerenv").exists():
        raise RuntimeError("Bootstrap pilot requires its isolated disposable container")
    subprocess.run(["useradd", "-g", "staff", "-M", "tc"], check=True)
    with Path("/work/bootstrap.cpio").open("rb") as archive:
        subprocess.run(["/bin/busybox", "cpio", "-idmu"], stdin=archive, cwd="/", check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    shutil.copyfile("/work/micropython", "/usr/bin/micropython")
    Path("/usr/bin/micropython").chmod(0o755)
    Path("/etc/sysconfig").mkdir(exist_ok=True)
    Path("/etc/sysconfig/tcedir").symlink_to("/work/layout/tce")
    state = Path("/work/layout/tce/sendspin")
    fixture = json.loads(Path("/work/fixture.json").read_text())
    fields = ("sendspin-cli.conf", "enabled", "cpp-state/state", "sendspin-state.json")
    before = {name: (state / name).read_bytes() for name in fields}
    account = pwd.getpwnam("tc")

    def command(*args, input=None):
        return subprocess.run(["/usr/local/bin/pcp-sendspin-update", *args], input=input,
                              capture_output=True, check=True, timeout=20).stdout

    def status():
        return json.loads(command("status"))

    def tc_admission():
        def as_tc():
            os.setgid(account.pw_gid)
            os.setuid(account.pw_uid)

        source = "\n".join("f=open('/etc/sysconfig/tcedir/optional/" + name + "','rb'); assert f.read(4)==b'hsqs'; f.close()"
                           for name in ("pcp-sendspin.tcz", "pcp-sendspin-www.tcz"))
        subprocess.run(["/usr/bin/micropython", "-c", source], check=True, timeout=10,
                       preexec_fn=as_tc, capture_output=True)

    def boot():
        shutil.rmtree("/var/run/pcp-sendspin-updater", ignore_errors=True)
        subprocess.run(["/bin/busybox", "ash", "/usr/local/tce.installed/pcp-sendspin-bootstrap"],
                       check=True, timeout=20, capture_output=True)
        tc_admission()
        return status()

    assert boot()["running"] == fixture["A"]
    # This is exactly the later tce-bootload post-link entry point.
    subprocess.run(["/bin/busybox", "ash", "/usr/local/tce.installed/pcp-sendspin-www"], check=True)
    assert 'href="sendspin.cgi"' in Path("/var/www/cgi-bin/pcp-functions").read_text()
    bundle = Path("/work/B/update.pcpsu").read_bytes()
    assert json.loads(command("receive", str(len(bundle)), input=bundle))["generation"] == fixture["B"]
    assert json.loads(command("install", fixture["B"]))["pending_reboot"]
    assert status()["running"] == fixture["A"]
    candidate_generation = boot()["running"]
    assert candidate_generation == fixture["B"]
    assert json.loads(command("rollback"))["pending_reboot"]
    assert boot()["running"] == fixture["A"]
    assert {name: (state / name).read_bytes() for name in fields} == before
    (state / "updates/selection.json").write_text(json.dumps({
        "schema": 1, "selected": fixture["A"], "previout": None,
    }))
    recovered = boot()
    assert recovered["running"] == fixture["A"] and recovered["recovery"]
    assert json.loads(command("recover-factory"))["running"] == fixture["A"]
    for name in ("pcp-sendspin.tcz", "pcp-sendspin-www.tcz"):
        payload = Path("/etc/sysconfig/tcedir/optional") / name
        checksum = Path(str(payload) + ".md5.txt").read_text()
        assert checksum == hashlib.md5(payload.read_bytes()).hexdigest() + "  " + name + "\n"
    for path in Path("/usr/local/tce.installed").glob("pcp-sendspin*"):
        subprocess.run(["/bin/busybox", "ash", "-n", path], check=True)
    result = {"upgrade_rollback": "A -> B -> A", "candidate_generation": candidate_generation,
              "extracted_bootstrap_hooks": True,
              "tc_loader_admission": True, "shared_web_post_link": True,
              "player_data_preserved": True, "generation_checksum_links": True,
              "corrupt_selection_keys_recovered": True,
              "physical_reboot": False}
    Path("/work/target-result.json").write_text(json.dumps(result))
    print(json.dumps(result))


try:
    main()
finally:
    # Only this generated fixture mount is mutable; restore its host ownership
    # before TemporaryDirectory cleanup. Never follow generation symlinks.
    if os.geteuid() == 0 and Path("/.dockerenv").exists():
        uid, gid = int(sys.argv[1]), int(sys.argv[2])
        for parent, directories, files in os.walk("/work", followlinks=False):
            for name in directories + files:
                os.chown(Path(parent) / name, uid, gid, follow_symlinks=False)
            os.chown(parent, uid, gid)
