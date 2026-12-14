"""Fixed updater entry point. No replaceable player or web-helper dependency."""

import json
import os
import sys

from store import Store
from update_format import decimal, MAX_BUNDLE


def main(arguments):
    updater = Store(
        os.getenv("SENDSPIN_UPDATE_STATE_ROOT") or "/etc/sysconfig/tcedir/sendspin",
        os.getenv("SENDSPIN_UPDATE_RUN_ROOT") or "/var/run/pcp-sendspin-updater",
        os.getenv("SENDSPIN_UPDATE_TRUST_ROOT") or "/usr/local/share/pcp-sendspin-updater",
    )
    if arguments and arguments[0] == "web":
        from web import handle
        handle(updater, arguments[1:])
        return
    if arguments == ["boot-select"]:
        result = updater.boot_select()
    elif arguments == ["status"]:
        result = updater.inspect()
    elif len(arguments) == 2 and arguments[0] == "receive":
        generation = updater.receive(sys.stdin.buffer, decimal(arguments[1], MAX_BUNDLE))
        result = {"generation": generation}
    elif len(arguments) == 2 and arguments[0] == "install":
        result = updater.install(arguments[1])
    elif arguments == ["rollback"]:
        result = updater.rollback()
    elif arguments == ["cancel-pending"]:
        result = updater.cancel_pending()
    elif arguments == ["recover-factory"]:
        result = updater.recover_factory()
    else:
        raise ValueError("Unknown updater action")
    print(json.dumps(result))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (ValueError, OSError, KeyError) as error:
        print("pcp-sendspin-update: " + str(error), file=sys.stderr)
        sys.exit(1)
