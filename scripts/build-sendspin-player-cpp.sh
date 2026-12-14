#!/bin/sh
set -eu

if [ "${1:-}" != --print-inputs ]; then
    [ "$#" -eq 2 ] || { echo 'usage: build-sendspin-player-cpp.sh VERSION ABSOLUTE_OUTPUT_DIR' >&2; exit 2; }
    case "$1" in v[0-9]*) ;; *) echo 'expected a v-prefixed version' >&2; exit 2 ;; esac
    case "$1" in *[!0-9A-Za-z._-]*) echo 'invalid version' >&2; exit 2 ;; esac
    case "$2" in /*) ;; *) echo 'output directory must be absolute' >&2; exit 2 ;; esac
    if [ -e "$2/sendspin-cli-linux-arm64" ] || [ -e "$2/sendspin-cli-linux-arm64-$1.tar.gz" ]; then
        echo 'refusing to overwrite existing player artifacts' >&2
        exit 2
    fi
fi

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec python3 "$SCRIPT_DIR/../pcp_sendspin/cpp_builder.py" "$@"
